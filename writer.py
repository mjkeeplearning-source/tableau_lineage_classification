import csv
import json
import logging
import os
import re

from classifier import extract_formula_semantics

log = logging.getLogger(__name__)

LINEAGE_FIELDS = [
    "server_url", "site_id", "site_name", "workbook_id", "workbook_url",
    "workbook", "project", "sheet", "datasource",
    "db_type", "server", "port", "schema", "table",
    "field_name", "field_description", "field_formula", "field_type", "field_role",
]

CLASSIFICATION_FIELDS = [
    "server_url", "site_id", "site_name", "workbook_id", "workbook_url",
    "workbook", "project",
    "business_summary", "pii", "pii_reason",
    "regulatory", "regulatory_label", "regulatory_risk", "regulatory_reason",
]


def resolve_output_folder(env_name: str, site_id: str) -> str:
    """Return output folder path <env>/<site>, creating it if needed."""
    site = site_id if site_id else "default"
    folder = os.path.join(env_name, site)
    os.makedirs(folder, exist_ok=True)
    return folder


def filter_lineage_rows(rows: list[dict]) -> list[dict]:
    """Return only direct DB column rows — ColumnField with a real upstream table."""
    return [r for r in rows if r.get("field_type") == "ColumnField" and r.get("table")]


def build_classifier_json(workbook_rows: list[dict]) -> dict:
    """Build structured classifier input from raw lineage rows for one workbook.

    Includes all field types (not just ColumnFields). Calculated field formulas
    are replaced with extracted semantics. Saved as JSON for auditability.
    """
    wb = workbook_rows[0]
    sheets = sorted({r["sheet"] for r in workbook_rows})
    tables = sorted({r["table"] for r in workbook_rows if r["table"]})
    schemas = sorted({r["schema"] for r in workbook_rows if r["schema"]})
    db_types = sorted({r["db_type"] for r in workbook_rows if r["db_type"]})

    fields = {}
    for r in workbook_rows:
        name = r["field_name"]
        if name in fields:
            continue
        semantics = None
        if r.get("field_type") == "CalculatedField" and r.get("field_formula"):
            semantics = extract_formula_semantics(r["field_formula"])
        fields[name] = {
            "type": r.get("field_type", ""),
            "role": r.get("field_role", ""),
            "description": r.get("field_description", ""),
            "semantics": semantics,
        }

    return {
        "server_url": wb["server_url"],
        "site_id": wb["site_id"],
        "site_name": wb["site_name"],
        "workbook_id": wb["workbook_id"],
        "workbook_url": wb["workbook_url"],
        "workbook": wb["workbook"],
        "project": wb["project"],
        "sheets": sheets,
        "tables": tables,
        "schemas": schemas,
        "db_types": db_types,
        "fields": fields,
    }


def workbook_json_path(output_folder: str, workbook_name: str, workbook_id: str) -> str:
    """Return path for the per-workbook classifier JSON file."""
    safe = re.sub(r'[^\w]', '_', workbook_name).strip('_')
    filename = f"{safe}_{workbook_id[-4:]}.json"
    return os.path.join(output_folder, "workbooks", filename)


def write_json(data: dict, path: str) -> None:
    """Write a dict to a JSON file, creating parent directories as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.info("Wrote %s", path)


def write_csv(rows: list[dict], path: str, fields: list[str]) -> None:
    """Write rows to a CSV file with the given field order."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    log.info("Wrote %d rows to %s", len(rows), path)
