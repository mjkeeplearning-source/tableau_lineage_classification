# Deployment Gate — Design Spec

**Date:** 2026-05-24
**Scope:** End-to-end automated deployment pipeline for Tableau workbooks from DEV to PROD, with PII/regulatory gating and lineage-overlap detection.

---

## Problem

Tableau workbooks are currently deployed from DEV to PROD manually with no automated checks. This risks:
- Deploying workbooks that expose PII or fall under GDPR/FCA/PRA regulatory frameworks
- Creating duplicate reports that query the same database tables as existing PROD workbooks

---

## Solution

A single CLI command that:
1. Fetches lineage for the nominated DEV workbook
2. Classifies it via Claude
3. Runs gate checks (PII/regulatory + table overlap against PROD inventory)
4. If all gates pass: downloads the workbook from DEV and publishes it to PROD via TSC, then updates the PROD inventory
5. Outputs structured JSON at every step — rejected or deployed

---

## Command Interface

```bash
python deploy_gate.py "https://tableau-dev.company.com/#/site/dev/workbooks/abc123"
```

- Input: single Tableau workbook URL (DEV)
- Output: JSON to stdout
- Exit code: `0` = deployed, `1` = rejected or error

The URL is the only user-supplied input. Source credentials are resolved by matching the server host against `config.yaml`. Target env is specified in `config.yaml` under `deployment`.

---

## Config Addition

```yaml
deployment:
  target_env: prod       # must match an environment name in environments[]
  target_site_id: ""     # empty string = default site
```

Source env is inferred from the workbook URL — no need to specify it explicitly.

---

## Output JSON

### Rejected

```json
{
  "status": "rejected",
  "workbook_id": "abc123-...",
  "workbook_name": "Sales Dashboard",
  "workbook_url": "https://tableau-dev.company.com/#/site/dev/workbooks/abc123",
  "rejections": [
    {
      "rule": "pii",
      "reason": "Contains employee NI numbers and salary data"
    },
    {
      "rule": "regulatory",
      "label": "GDPR",
      "risk": "High",
      "reason": "Personal data without documented legal basis"
    },
    {
      "rule": "table_overlap",
      "reason": "Exact table set already exists in PROD",
      "conflicting_workbooks": [
        {
          "name": "HR Report",
          "url": "https://tableau.company.com/#/site/default/workbooks/456"
        }
      ]
    }
  ],
  "classification": {
    "pii": "Yes",
    "pii_reason": "...",
    "regulatory": "Yes",
    "regulatory_label": "GDPR",
    "regulatory_risk": "High",
    "regulatory_reason": "..."
  }
}
```

**All gate checks run regardless** — the output shows every rejection reason at once, not just the first.

### Deployed

```json
{
  "status": "deployed",
  "workbook_id": "xyz789-...",
  "workbook_name": "Sales Dashboard",
  "workbook_url": "https://tableau.company.com/#/site/default/workbooks/xyz789",
  "classification": {
    "pii": "No",
    "pii_reason": "...",
    "regulatory": "No",
    "regulatory_label": "",
    "regulatory_risk": "Low",
    "regulatory_reason": "..."
  }
}
```

The `workbook_url` in the deployed response is the **PROD** URL of the newly published workbook.

---

## Pipeline Flow

```
deploy_gate.py "<dev_workbook_url>"
  │
  ├─ 1. parse_workbook_url() → server_url, site_id, workbook_id
  ├─ 2. config.py → find source env credentials (match server_url)
  ├─ 3. config.py → find target env credentials (deployment.target_env)
  │
  ├─ 4. tableau.py → authenticate(DEV) → TSC.Server
  ├─ 5. tableau.py → get_workbook_by_id(dev_server, workbook_id) → WorkbookItem
  ├─ 6. tableau.py → fetch_workbook_lineage(dev_server, workbook, ...) → rows[]
  │
  ├─ 7. writer.py → build_classifier_json(rows)
  ├─ 8. classifier.py → classify_workbook(json, api_key) → classification{}
  │
  ├─ 9. inventory.py → load PROD lineage.csv
  ├─ 10. inventory.py → check_pii_regulatory(classification) → rejections[]
  ├─ 11. inventory.py → check_table_overlap(rows, prod_lineage) → rejections[]
  │
  ├─ [if any rejections] → print JSON, exit 1
  │
  ├─ 12. deployer.py → download_workbook(dev_server, workbook_id) → .twbx path
  ├─ 13. tableau.py → authenticate(PROD) → TSC.Server
  ├─ 14. deployer.py → publish_workbook(prod_server, twbx_path, project_name)
  │
  └─ 15. inventory.py → update_inventory(rows, classification, prod_details)
         → append to prod/<site>/lineage.csv
         → append to prod/<site>/classification.csv
         → print deployed JSON, exit 0
```

---

## New Files

### `deploy_gate.py`
CLI entry point. Orchestrates the pipeline above. Outputs JSON to stdout. No business logic — delegates to modules.

### `deployer.py`
TSC-based workbook transfer. Two functions:
- `download_workbook(server, workbook_id, tmp_dir) → str` — downloads `.twbx` to a temp file, returns path
- `publish_workbook(server, twbx_path, project_name) → WorkbookItem` — publishes with mode `Overwrite`

Uses the existing `TSC.Server` returned by `authenticate()`. No new auth code needed.

### `inventory.py`
PROD inventory read/check/update. Key functions:
- `load_lineage(folder) → list[dict]` — reads `lineage.csv`
- `check_pii_regulatory(classification) → list[dict]` — returns rejection dicts for pii/regulatory rules
- `check_table_overlap(dev_rows, prod_lineage, prod_server_url, prod_site_id) → list[dict]` — exact (schema, table) set comparison
- `update_inventory(lineage_rows, classification, workbook, deployed_wb, folder, prod_server_url, prod_site_id, prod_site_name)` — appends rows to both CSVs with PROD coordinates

---

## Existing Files — Changes

### `tableau.py`
Add one function:
- `get_workbook_by_id(server, workbook_id) → WorkbookItem` — fetches a single workbook by ID using TSC filter

No other changes.

### `config.py`
Add two functions:
- `find_env_by_server(config, server_url, site_id) → dict` — matches server host to credentials
- `find_deployment_target(config) → dict` — reads `deployment` block and returns target env credentials

No other changes.

---

## Gate Rules

### Rule 1 — PII
Fires if `classification["pii"] == "Yes"`.
Rejection: `{ "rule": "pii", "reason": classification["pii_reason"] }`

### Rule 2 — Regulatory
Fires if `classification["regulatory"] == "Yes"`.
Rejection: `{ "rule": "regulatory", "label": ..., "risk": ..., "reason": ... }`

### Rule 3 — Table Overlap
- From DEV lineage rows: collect `(schema, table)` pairs where `field_type == "ColumnField"` and `table` is non-empty (same filter as `filter_lineage_rows`)
- From PROD `lineage.csv`: group rows by `workbook_id`, compute the same `(schema, table)` set per workbook
- If any PROD workbook's set **exactly equals** the DEV set → rejection listing that workbook's name + PROD URL

Comparison uses `(schema, table)` only — server hostname is excluded because DEV and PROD databases may be on different hosts with identical schemas.

---

## PROD Inventory

The PROD inventory is the existing output of running `extract_lineage.py` with the `prod` environment active. No separate scan script is needed — it's already built.

Inventory files used by the gate:
- `prod/<site>/lineage.csv` — for table overlap checks
- `prod/<site>/classification.csv` — not needed for gate checks (Claude re-classifies the DEV workbook fresh), but updated after deployment

After a successful deployment, `inventory.py` appends to both CSVs with PROD coordinates (`server_url`, `site_id`, `site_name`, `workbook_id`, `workbook_url` updated to reflect PROD values).

---

## PROD Inventory — Initial Scan

Before the gate can run, PROD must be scanned once:
```bash
# Set prod in active_environments in config.yaml, then:
uv run python extract_lineage.py
```

This produces `prod/<site>/lineage.csv` and `prod/<site>/classification.csv` — the gate reads these directly.

---

## Error Handling

| Scenario | Behaviour |
|---|---|
| Workbook URL doesn't match any env in config | Exit 1, JSON error with message |
| Workbook ID not found on DEV | Exit 1, JSON error |
| Claude API fails | Exit 1, JSON error (do not deploy without classification) |
| PROD inventory files missing | Exit 1, JSON error with instruction to run full scan first |
| TSC download fails | Exit 1, JSON error |
| TSC publish fails | Exit 1, JSON error (inventory not updated — workbook not in PROD) |

---

## Not In Scope

- Frontend UI (JSON output is designed to support a future frontend)
- Datasource-only deployments (workbooks only for now)
- Incremental re-scan of PROD (re-run `extract_lineage.py` to refresh)
- Role-based access control / approval workflows
