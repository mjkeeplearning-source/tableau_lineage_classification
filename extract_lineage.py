import logging
import os
import sys
from collections import defaultdict

from classifier import classify_workbook
from config import active_sites, load_config
from tableau import authenticate, fetch_all_workbooks, fetch_workbook_lineage, get_site_name
from writer import (
    CLASSIFICATION_FIELDS, LINEAGE_FIELDS,
    build_classifier_json, filter_lineage_rows,
    resolve_output_folder, workbook_json_path,
    write_csv, write_json,
)

log = logging.getLogger(__name__)


def _configure_logging(log_config: dict) -> None:
    """Set up root logger with console + optional file handler from config."""
    level = getattr(logging, log_config.get("level", "INFO").upper(), logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    root = logging.getLogger()
    root.setLevel(level)

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    root.addHandler(console)

    log_file = log_config.get("file")
    if log_file:
        os.makedirs(os.path.dirname(log_file), exist_ok=True)
        file_handler = logging.FileHandler(log_file, encoding="utf-8")
        file_handler.setFormatter(fmt)
        root.addHandler(file_handler)


def run_site(site: dict, api_key: str) -> None:
    """Run full lineage + classification pipeline for one site."""
    server = authenticate(site["server"], site["site_id"], site["token_name"], site["token_value"])
    site_name = get_site_name(server)
    output_folder = resolve_output_folder(site["env_name"], site["site_id"])

    workbooks = fetch_all_workbooks(server)
    if not workbooks:
        log.warning("No workbooks found on site %s / %s", site["env_name"], site["site_id"] or "default")
        return

    # Phase 1 — lineage (clean: ColumnField rows with real upstream tables only)
    all_lineage_rows = []
    workbook_rows_map = defaultdict(list)

    for wb in workbooks:
        rows = fetch_workbook_lineage(server, wb, site["server"], site["site_id"], site_name)
        all_lineage_rows.extend(filter_lineage_rows(rows))
        if rows:
            workbook_rows_map[wb.id].extend(rows)

    write_csv(all_lineage_rows, os.path.join(output_folder, "lineage.csv"), LINEAGE_FIELDS)

    if site["lineage_only"]:
        log.info("lineage_only=true — skipping classification")
        return

    # Phase 2 — classification (uses full rows including calculated fields)
    classification_rows = []
    for wb_id, rows in workbook_rows_map.items():
        workbook_json = build_classifier_json(rows)
        json_path = workbook_json_path(output_folder, workbook_json["workbook"], wb_id)
        write_json(workbook_json, json_path)

        classification = classify_workbook(workbook_json, api_key)
        classification_rows.append({
            "server_url": workbook_json["server_url"],
            "site_id": workbook_json["site_id"],
            "site_name": workbook_json["site_name"],
            "workbook_id": workbook_json["workbook_id"],
            "workbook_url": workbook_json["workbook_url"],
            "workbook": workbook_json["workbook"],
            "project": workbook_json["project"],
            **classification,
        })

    write_csv(classification_rows, os.path.join(output_folder, "classification.csv"), CLASSIFICATION_FIELDS)
    log.info("Done. Output: %s/", output_folder)


def main() -> None:
    config = load_config("config.yaml")
    _configure_logging(config.get("logging", {}))
    api_key = config["anthropic_key"]
    sites = active_sites(config)

    if not sites:
        log.error("No active environments in config.yaml")
        sys.exit(1)

    for site in sites:
        log.info("Processing env=%s site=%s", site["env_name"], site["site_id"] or "default")
        try:
            run_site(site, api_key)
        except Exception as e:
            log.error("Failed for env=%s site=%s: %s", site["env_name"], site["site_id"] or "default", e)


if __name__ == "__main__":
    main()
