# Tableau Workbook Lineage Extractor Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Extract sheet-level field lineage for all published Tableau workbooks and write two CSVs per site — `lineage.csv` (one row per field used in a sheet) and `classification.csv` (AI-generated business summary + PII/regulatory classification per workbook).

**Architecture:** Two-phase pipeline. Phase 1 authenticates to Tableau Server with a Personal Access Token, queries the Metadata GraphQL API per workbook to traverse sheets → upstreamFields → upstreamTables, and writes `lineage.csv`. Phase 2 sends each workbook's lineage context to Claude (`claude-sonnet-4-6`) and writes `classification.csv`.

**Tech Stack:** Python 3.11+, uv, `tableauserverclient`, `anthropic`, `csv` (stdlib), `logging` (stdlib)

---

## File Structure

```
/Users/mj/Documents/vive_project/test/   ← git repo root (working directory)
  pyproject.toml          ← uv project config + dependencies
  extract_lineage.py      ← CLI entry point + main pipeline (argparse + orchestration)
  tableau.py              ← Tableau auth, workbook fetch, GraphQL lineage query
  classifier.py           ← Claude API: build_prompt + classify_workbook
  writer.py               ← resolve_output_folder + write_csv
  tests/
    test_writer.py        ← unit tests: resolve_output_folder, write_csv
    test_classifier.py    ← unit tests: build_prompt, parse_classification
  docs/                   ← spec and plan (already exists)
```

---

## Task 1: Project Setup

**Files:**
- Create: `pyproject.toml`

- [ ] **Step 1: Initialise uv project in current directory**

Run from `/Users/mj/Documents/vive_project/test/`:

```bash
uv init --name extract-lineage --python 3.11
rm hello.py
```

Expected: `pyproject.toml`, `.python-version` created. Remove the scaffold `hello.py`.

- [ ] **Step 2: Add dependencies**

```bash
uv add tableauserverclient anthropic
uv add --dev pytest
```

Expected: `uv.lock` created, packages installed.

- [ ] **Step 3: Verify pyproject.toml looks correct**

`pyproject.toml` should contain:

```toml
[project]
name = "extract-lineage"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "tableauserverclient",
    "anthropic",
]

[tool.uv]
dev-dependencies = ["pytest"]
```

- [ ] **Step 4: Create empty module files**

```bash
touch extract_lineage.py tableau.py classifier.py writer.py
mkdir tests && touch tests/__init__.py tests/test_writer.py tests/test_classifier.py
```

- [ ] **Step 5: Commit**

```bash
git add pyproject.toml uv.lock extract_lineage.py tableau.py classifier.py writer.py tests/
git commit -m "feat: project setup with dependencies"
```

---

## Task 2: Writer Module

**Files:**
- Create: `writer.py`
- Test: `tests/test_writer.py`

- [ ] **Step 1: Write failing tests**

`tests/test_writer.py`:

```python
import csv
import os
import pytest
from writer import resolve_output_folder, LINEAGE_FIELDS, CLASSIFICATION_FIELDS


def test_resolve_output_folder_default_site():
    assert resolve_output_folder("") == "default"


def test_resolve_output_folder_named_site():
    assert resolve_output_folder("sales_site") == "sales_site"


def test_resolve_output_folder_creates_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = resolve_output_folder("mysite")
    assert os.path.isdir(folder)


def test_write_csv_creates_file(tmp_path):
    from writer import write_csv
    output = tmp_path / "out.csv"
    rows = [{"a": 1, "b": 2}]
    fields = ["a", "b"]
    write_csv(rows, str(output), fields)
    assert output.exists()


def test_write_csv_correct_headers(tmp_path):
    from writer import write_csv
    output = tmp_path / "out.csv"
    rows = [{"a": "x", "b": "y"}]
    fields = ["a", "b"]
    write_csv(rows, str(output), fields)
    with open(output) as f:
        reader = csv.DictReader(f)
        assert reader.fieldnames == ["a", "b"]


def test_write_csv_correct_rows(tmp_path):
    from writer import write_csv
    output = tmp_path / "out.csv"
    rows = [{"a": "hello", "b": "world"}]
    fields = ["a", "b"]
    write_csv(rows, str(output), fields)
    with open(output) as f:
        reader = csv.DictReader(f)
        data = list(reader)
    assert data[0]["a"] == "hello"
    assert data[0]["b"] == "world"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_writer.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'writer'`

- [ ] **Step 3: Implement writer.py**

```python
import csv
import logging
import os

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


def resolve_output_folder(site_id: str) -> str:
    """Return output folder name for the given site, creating it if needed."""
    folder = site_id if site_id else "default"
    os.makedirs(folder, exist_ok=True)
    return folder


def write_csv(rows: list[dict], path: str, fields: list[str]) -> None:
    """Write rows to a CSV file with the given field order."""
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    log.info("Wrote %d rows to %s", len(rows), path)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_writer.py -v
```

Expected: all 6 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add writer.py tests/test_writer.py
git commit -m "feat: writer module — resolve_output_folder and write_csv"
```

---

## Task 3: Tableau Auth + Workbook Fetch

**Files:**
- Create: `tableau.py` (auth + workbook list functions)

- [ ] **Step 1: Implement authenticate and fetch functions**

`tableau.py`:

```python
import logging
import tableauserverclient as TSC

log = logging.getLogger(__name__)


def authenticate(server_url: str, site_id: str, token_name: str, token_value: str) -> TSC.Server:
    """Sign in to Tableau Server and return authenticated server object."""
    server = TSC.Server(server_url, use_server_version=True)
    auth = TSC.PersonalAccessTokenAuth(token_name, token_value, site_id=site_id)
    try:
        server.auth.sign_in(auth)
    except Exception as e:
        log.error("Authentication failed: %s", e)
        raise
    log.info("Authenticated to %s (site: %s)", server_url, site_id or "default")
    return server


def get_site_name(server: TSC.Server) -> str:
    """Return the display name of the currently signed-in site."""
    try:
        site = server.sites.get_by_id(server.site_id)
        return site.name
    except Exception:
        return server.site_id or "default"


def fetch_all_workbooks(server: TSC.Server) -> list:
    """Return all workbooks on the current site using automatic pagination."""
    workbooks = list(TSC.Pager(server.workbooks))
    log.info("Found %d workbooks", len(workbooks))
    return workbooks
```

- [ ] **Step 2: Verify import works**

```bash
uv run python -c "from tableau import authenticate, get_site_name, fetch_all_workbooks; print('OK')"
```

Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add tableau.py
git commit -m "feat: tableau auth and workbook list"
```

---

## Task 4: Lineage GraphQL Query

**Files:**
- Modify: `tableau.py` (add lineage query function)

- [ ] **Step 1: Add GraphQL query constant and fetch_workbook_lineage to tableau.py**

Append to `tableau.py`:

```python
_LINEAGE_QUERY = """
query WorkbookLineage($luid: String!) {
  workbooksConnection(filter: { luidWithin: [$luid] }) {
    nodes {
      name
      projectName
      luid
      sheetsConnection {
        nodes {
          name
          upstreamFields {
            name
            description
            __typename
            datasource { name }
            ... on ColumnField { role }
            ... on CalculatedField { role formula }
            upstreamTables {
              name
              schema
              connectionType
              database { connectionType }
              databaseServer { hostName port }
            }
          }
        }
      }
    }
  }
}
"""


def _workbook_url(server_url: str, site_id: str, workbook_id: str) -> str:
    if site_id:
        return f"{server_url}/#/site/{site_id}/workbooks/{workbook_id}"
    return f"{server_url}/#/workbooks/{workbook_id}"


def fetch_workbook_lineage(
    server: TSC.Server,
    workbook,
    server_url: str,
    site_id: str,
    site_name: str,
) -> list[dict]:
    """Query Metadata API and return lineage rows for a single workbook."""
    log.info("Processing workbook: %s (project: %s)", workbook.name, workbook.project_name)

    try:
        result = server.metadata.query(_LINEAGE_QUERY, variables={"luid": workbook.id})
    except Exception as e:
        log.error("GraphQL query failed for workbook %s: %s", workbook.name, e)
        return []

    nodes = result.get("data", {}).get("workbooksConnection", {}).get("nodes", [])
    if not nodes:
        log.warning("No metadata returned for workbook: %s", workbook.name)
        return []

    wb_node = nodes[0]
    wb_url = _workbook_url(server_url, site_id, workbook.id)
    base = {
        "server_url": server_url,
        "site_id": site_id,
        "site_name": site_name,
        "workbook_id": workbook.id,
        "workbook_url": wb_url,
        "workbook": workbook.name,
        "project": workbook.project_name or "",
    }

    sheets = wb_node.get("sheetsConnection", {}).get("nodes", [])
    if not sheets:
        log.warning("Workbook has no sheets: %s", workbook.name)
        return []

    rows = []
    for sheet in sheets:
        sheet_name = sheet["name"]
        fields = sheet.get("upstreamFields", [])

        if not fields:
            log.warning("Sheet has no upstream fields: %s / %s", workbook.name, sheet_name)
            continue

        log.info("  Sheet: %s — %d fields used", sheet_name, len(fields))

        for field in fields:
            datasource_name = (field.get("datasource") or {}).get("name", "")
            field_type = field.get("__typename", "")
            field_role = field.get("role", "")
            field_description = field.get("description") or ""
            field_formula = field.get("formula") or ""
            tables = field.get("upstreamTables") or []

            if not tables:
                log.warning("Field '%s' has no upstream tables in sheet '%s'", field["name"], sheet_name)
                rows.append({
                    **base,
                    "sheet": sheet_name,
                    "datasource": datasource_name,
                    "db_type": "", "server": "", "port": "",
                    "schema": "", "table": "",
                    "field_name": field["name"],
                    "field_description": field_description,
                    "field_formula": field_formula,
                    "field_type": field_type,
                    "field_role": field_role,
                })
                continue

            for table in tables:
                db_server = table.get("databaseServer") or {}
                db = table.get("database") or {}
                rows.append({
                    **base,
                    "sheet": sheet_name,
                    "datasource": datasource_name,
                    "db_type": table.get("connectionType") or db.get("connectionType", ""),
                    "server": db_server.get("hostName", ""),
                    "port": str(db_server.get("port", "") or ""),
                    "schema": table.get("schema", ""),
                    "table": table.get("name", ""),
                    "field_name": field["name"],
                    "field_description": field_description,
                    "field_formula": field_formula,
                    "field_type": field_type,
                    "field_role": field_role,
                })

    return rows
```

- [ ] **Step 2: Verify import works**

```bash
uv run python -c "from tableau import fetch_workbook_lineage; print('OK')"
```

Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add tableau.py
git commit -m "feat: lineage GraphQL query — sheet-level field traversal"
```

---

## Task 5: Claude Classifier

**Files:**
- Create: `classifier.py`
- Test: `tests/test_classifier.py`

- [ ] **Step 1: Write failing tests**

`tests/test_classifier.py`:

```python
import json
import pytest
from classifier import build_prompt, parse_classification


def _sample_rows():
    return [
        {
            "workbook": "Mortgage Approvals",
            "project": "Retail Banking",
            "sheet": "Monthly Summary",
            "datasource": "loans_ds",
            "db_type": "snowflake",
            "server": "bank.snowflakecomputing.com",
            "schema": "retail",
            "table": "mortgage_applications",
            "field_name": "Customer NI Number",
            "field_description": "National Insurance number of the mortgage applicant",
            "field_formula": "",
            "field_type": "ColumnField",
            "field_role": "Dimension",
        },
        {
            "workbook": "Mortgage Approvals",
            "project": "Retail Banking",
            "sheet": "Monthly Summary",
            "datasource": "loans_ds",
            "db_type": "snowflake",
            "server": "bank.snowflakecomputing.com",
            "schema": "retail",
            "table": "mortgage_applications",
            "field_name": "Approved Mortgage Amount",
            "field_description": "Total mortgage value approved for the applicant",
            "field_formula": "",
            "field_type": "ColumnField",
            "field_role": "Measure",
        },
        {
            "workbook": "Mortgage Approvals",
            "project": "Retail Banking",
            "sheet": "Monthly Summary",
            "datasource": "loans_ds",
            "db_type": "snowflake",
            "server": "bank.snowflakecomputing.com",
            "schema": "retail",
            "table": "",
            "field_name": "Affordability Risk",
            "field_description": "Risk band based on LTV ratio",
            "field_formula": "IF [LTV Ratio] > 0.9 THEN 'High' ELSE 'Low' END",
            "field_type": "CalculatedField",
            "field_role": "Dimension",
        },
    ]


def test_build_prompt_contains_workbook_name():
    prompt = build_prompt(_sample_rows())
    assert "Mortgage Approvals" in prompt


def test_build_prompt_contains_table_name():
    prompt = build_prompt(_sample_rows())
    assert "mortgage_applications" in prompt


def test_build_prompt_contains_field_name():
    prompt = build_prompt(_sample_rows())
    assert "Customer NI Number" in prompt


def test_build_prompt_contains_field_description():
    prompt = build_prompt(_sample_rows())
    assert "National Insurance number" in prompt


def test_build_prompt_separates_dimensions():
    prompt = build_prompt(_sample_rows())
    assert "Dimensions" in prompt
    assert "Customer NI Number" in prompt.split("Dimensions")[1].split("Measures")[0]


def test_build_prompt_separates_measures():
    prompt = build_prompt(_sample_rows())
    assert "Measures" in prompt
    assert "Approved Mortgage Amount" in prompt.split("Measures")[1]


def test_build_prompt_includes_calculated_field_formula():
    prompt = build_prompt(_sample_rows())
    assert "Calculated Fields" in prompt
    assert "Affordability Risk" in prompt
    # Should show extracted semantics, not raw formula
    assert "LTV Ratio" in prompt
    assert "High" in prompt
    assert "IF [LTV Ratio] > 0.9 THEN" not in prompt  # raw formula must NOT appear


# --- extract_formula_semantics tests ---

def test_extract_formula_semantics_field_references():
    from classifier import extract_formula_semantics
    result = extract_formula_semantics("IF [LTV Ratio] > 0.9 THEN 'High' ELSE 'Low' END")
    assert "LTV Ratio" in result["references"]


def test_extract_formula_semantics_string_outputs():
    from classifier import extract_formula_semantics
    result = extract_formula_semantics("IF [LTV Ratio] > 0.9 THEN 'High' ELSE 'Low' END")
    assert "High" in result["outputs"]
    assert "Low" in result["outputs"]


def test_extract_formula_semantics_numeric_thresholds():
    from classifier import extract_formula_semantics
    result = extract_formula_semantics("IF [LTV Ratio] > 0.9 THEN 'High' ELSE 'Low' END")
    assert any("0.9" in t for t in result["thresholds"])


def test_extract_formula_semantics_lod_keyword():
    from classifier import extract_formula_semantics
    result = extract_formula_semantics("{ FIXED [Customer ID] : SUM([Balance]) }")
    assert "LOD: FIXED" in result["patterns"]


def test_extract_formula_semantics_case_pattern():
    from classifier import extract_formula_semantics
    formula = "CASE [Risk Category] WHEN 'PEP' THEN 'High' WHEN 'Standard' THEN 'Low' END"
    result = extract_formula_semantics(formula)
    assert "CASE/WHEN" in result["patterns"]
    assert "PEP" in result["outputs"]
    assert "High" in result["outputs"]


def test_extract_formula_semantics_empty_formula():
    from classifier import extract_formula_semantics
    result = extract_formula_semantics("")
    assert result["references"] == []
    assert result["outputs"] == []
    assert result["thresholds"] == []
    assert result["patterns"] == []


def test_build_prompt_contains_uk_bank_context():
    prompt = build_prompt(_sample_rows())
    assert "UK" in prompt or "bank" in prompt.lower()


def test_parse_classification_valid_json():
    raw = json.dumps({
        "business_summary": "Tracks mortgage approvals",
        "pii": "Yes",
        "pii_reason": "Contains NI numbers",
        "regulatory": "Yes",
        "regulatory_label": "FCA",
        "regulatory_risk": "High",
        "regulatory_reason": "Mortgage lending regulated by FCA",
    })
    result = parse_classification(raw)
    assert result["pii"] == "Yes"
    assert result["regulatory_label"] == "FCA"


def test_parse_classification_invalid_json_returns_empty():
    result = parse_classification("not json at all")
    assert result["pii"] == ""
    assert result["business_summary"] == ""


def test_parse_classification_json_in_markdown_block():
    raw = '```json\n{"business_summary": "x", "pii": "No", "pii_reason": "", "regulatory": "No", "regulatory_label": "", "regulatory_risk": "", "regulatory_reason": ""}\n```'
    result = parse_classification(raw)
    assert result["pii"] == "No"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_classifier.py -v
```

Expected: FAIL — `ModuleNotFoundError: No module named 'classifier'`

- [ ] **Step 3: Implement classifier.py**

```python
import json
import logging
import re
from anthropic import Anthropic

log = logging.getLogger(__name__)


def extract_formula_semantics(formula: str) -> dict:
    """Extract semantic elements from a Tableau calculated field formula.

    Returns references, output values, numeric thresholds, and pattern labels
    instead of passing the raw formula to Claude — token-efficient and higher signal.
    """
    if not formula:
        return {"references": [], "outputs": [], "thresholds": [], "patterns": []}

    references = list(dict.fromkeys(re.findall(r'\[([^\]]+)\]', formula)))
    outputs = list(dict.fromkeys(re.findall(
        r"(?:THEN|ELSE|WHEN|=)\s*'([^']+)'", formula, re.IGNORECASE
    )))
    thresholds = list(dict.fromkeys(re.findall(r'([><=!]+\s*[\d.]+)', formula)))

    patterns = []
    if re.search(r'\bCASE\b', formula, re.IGNORECASE):
        patterns.append("CASE/WHEN")
    elif re.search(r'\bIF\b', formula, re.IGNORECASE):
        patterns.append("IF/THEN")
    lod = re.findall(r'\b(FIXED|INCLUDE|EXCLUDE)\b', formula, re.IGNORECASE)
    if lod:
        patterns.append(f"LOD: {', '.join(sorted({k.upper() for k in lod}))}")

    return {
        "references": references,
        "outputs": outputs,
        "thresholds": thresholds,
        "patterns": patterns,
    }

log = logging.getLogger(__name__)

_EMPTY_CLASSIFICATION = {
    "business_summary": "",
    "pii": "",
    "pii_reason": "",
    "regulatory": "",
    "regulatory_label": "",
    "regulatory_risk": "",
    "regulatory_reason": "",
}

_SYSTEM_PROMPT = """You are a data governance analyst at a UK-based bank.
Analyse the provided Tableau workbook metadata and respond with a JSON object only — no explanation, no markdown.

Regulatory frameworks in scope: GDPR, FCA, PRA, Basel III, BCBS, FATCA, MiFID II, IFRS 9.

Respond with exactly this JSON structure:
{
  "business_summary": "<2-3 sentences: what the report is for and what business data it uses>",
  "pii": "<Yes or No>",
  "pii_reason": "<reason — which fields or tables indicate PII>",
  "regulatory": "<Yes or No>",
  "regulatory_label": "<applicable framework(s), e.g. GDPR, FCA, PRA>",
  "regulatory_risk": "<High, Medium, or Low>",
  "regulatory_reason": "<reason — why this regulatory classification applies>"
}"""


def _field_line(name: str, desc: str) -> str:
    return f"  - {name} — {desc}" if desc else f"  - {name}"


def build_prompt(workbook_rows: list[dict]) -> str:
    """Build a classification prompt from lineage rows for one workbook.

    Separates fields into Dimensions, Measures, and Calculated Fields so Claude
    can focus PII scan on dimensions and regulatory scan on measures/formulas.
    Uses field display names (captions) and descriptions, not raw DB column names.
    """
    wb = workbook_rows[0]
    sheets = sorted({r["sheet"] for r in workbook_rows})
    tables = sorted({r["table"] for r in workbook_rows if r["table"]})
    db_types = sorted({r["db_type"] for r in workbook_rows if r["db_type"]})
    schemas = sorted({r["schema"] for r in workbook_rows if r["schema"]})

    # Collect unique fields by name, preserving role/formula
    seen: dict[str, dict] = {}
    for r in workbook_rows:
        name = r["field_name"]
        if name not in seen:
            seen[name] = {
                "desc": r.get("field_description", ""),
                "role": r.get("field_role", ""),
                "formula": r.get("field_formula", ""),
                "type": r.get("field_type", ""),
            }

    dimensions, measures, calculated = [], [], []
    for name, meta in sorted(seen.items()):
        if meta["type"] == "CalculatedField":
            parts = []
            if meta["desc"]:
                parts.append(meta["desc"])
            if meta["formula"]:
                sem = extract_formula_semantics(meta["formula"])
                if sem["references"]:
                    parts.append(f"references: {', '.join(sem['references'])}")
                if sem["outputs"]:
                    parts.append(f"outputs: {', '.join(sem['outputs'])}")
                if sem["thresholds"]:
                    parts.append(f"thresholds: {', '.join(sem['thresholds'])}")
                if sem["patterns"]:
                    parts.append(f"pattern: {', '.join(sem['patterns'])}")
            detail = " | ".join(parts) if parts else ""
            calculated.append(f"  - {name} — {detail}" if detail else f"  - {name}")
        elif meta["role"] == "Measure":
            measures.append(_field_line(name, meta["desc"]))
        else:
            dimensions.append(_field_line(name, meta["desc"]))

    sections = (
        f"Workbook: {wb['workbook']}\n"
        f"Project: {wb['project']}\n"
        f"Sheets: {', '.join(sheets)}\n"
        f"Database types: {', '.join(db_types)}\n"
        f"Schemas: {', '.join(schemas)}\n"
        f"Tables: {', '.join(tables)}\n"
    )
    if dimensions:
        sections += "\nDimensions (used for filtering/grouping — check these for PII):\n"
        sections += "\n".join(dimensions) + "\n"
    if measures:
        sections += "\nMeasures (numerical values tracked — check these for regulatory metrics):\n"
        sections += "\n".join(measures) + "\n"
    if calculated:
        sections += "\nCalculated Fields (derived logic — check formulas for business rules and risk):\n"
        sections += "\n".join(calculated) + "\n"
    return sections


def parse_classification(raw: str) -> dict:
    """Parse Claude's JSON response, stripping markdown fences if present."""
    text = raw.strip()
    # Strip ```json ... ``` markdown fences
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if match:
        text = match.group(1).strip()
    try:
        data = json.loads(text)
        return {k: data.get(k, "") for k in _EMPTY_CLASSIFICATION}
    except json.JSONDecodeError:
        log.warning("Could not parse Claude response as JSON: %s", raw[:200])
        return dict(_EMPTY_CLASSIFICATION)


def classify_workbook(workbook_rows: list[dict], api_key: str) -> dict:
    """Call Claude to classify a workbook. Returns classification dict."""
    wb_name = workbook_rows[0]["workbook"]
    log.info("Classifying workbook: %s", wb_name)

    client = Anthropic(api_key=api_key)
    prompt = build_prompt(workbook_rows)

    try:
        response = client.messages.create(
            model="claude-sonnet-4-6",
            max_tokens=1024,
            system=_SYSTEM_PROMPT,
            messages=[{"role": "user", "content": prompt}],
        )
        raw = response.content[0].text
    except Exception as e:
        log.error("Claude API call failed for workbook %s: %s", wb_name, e)
        return dict(_EMPTY_CLASSIFICATION)

    return parse_classification(raw)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_classifier.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add classifier.py tests/test_classifier.py
git commit -m "feat: Claude classifier — build_prompt and classify_workbook"
```

---

## Task 6: CLI Entry Point + Main Pipeline

**Files:**
- Create: `extract_lineage.py`

- [ ] **Step 1: Implement extract_lineage.py**

```python
import argparse
import logging
import os
import sys
from collections import defaultdict

from classifier import classify_workbook
from tableau import authenticate, fetch_all_workbooks, fetch_workbook_lineage, get_site_name
from writer import CLASSIFICATION_FIELDS, LINEAGE_FIELDS, resolve_output_folder, write_csv

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger(__name__)


def parse_args():
    parser = argparse.ArgumentParser(description="Extract Tableau workbook lineage and AI classification.")
    parser.add_argument("--server", required=True, help="Tableau Server URL")
    parser.add_argument("--site", default="", help="Site ID (empty string for default site)")
    parser.add_argument("--token-name", required=True, dest="token_name", help="Personal Access Token name")
    parser.add_argument("--token-value", required=True, dest="token_value", help="Personal Access Token value")
    parser.add_argument("--anthropic-key", required=True, dest="anthropic_key", help="Anthropic API key")
    return parser.parse_args()


def main():
    args = parse_args()

    # Phase 1 — Lineage extraction
    server = authenticate(args.server, args.site, args.token_name, args.token_value)
    site_name = get_site_name(server)
    output_folder = resolve_output_folder(args.site)

    workbooks = fetch_all_workbooks(server)
    if not workbooks:
        log.warning("No workbooks found on site.")
        sys.exit(0)

    all_lineage_rows = []
    workbook_rows_map = defaultdict(list)  # workbook_id → rows

    for wb in workbooks:
        rows = fetch_workbook_lineage(server, wb, args.server, args.site, site_name)
        all_lineage_rows.extend(rows)
        if rows:
            workbook_rows_map[wb.id].extend(rows)

    lineage_path = os.path.join(output_folder, "lineage.csv")
    write_csv(all_lineage_rows, lineage_path, LINEAGE_FIELDS)

    # Phase 2 — AI classification
    classification_rows = []

    for wb_id, rows in workbook_rows_map.items():
        classification = classify_workbook(rows, args.anthropic_key)
        first = rows[0]
        classification_rows.append({
            "server_url": first["server_url"],
            "site_id": first["site_id"],
            "site_name": first["site_name"],
            "workbook_id": first["workbook_id"],
            "workbook_url": first["workbook_url"],
            "workbook": first["workbook"],
            "project": first["project"],
            **classification,
        })

    classification_path = os.path.join(output_folder, "classification.csv")
    write_csv(classification_rows, classification_path, CLASSIFICATION_FIELDS)

    log.info("Done. Output: %s/", output_folder)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Verify imports resolve cleanly**

```bash
uv run python -c "import extract_lineage; print('OK')"
```

Expected: `OK`

- [ ] **Step 3: Commit**

```bash
git add extract_lineage.py
git commit -m "feat: CLI entry point and main pipeline"
```

---

## Task 7: Run All Tests

- [ ] **Step 1: Run full test suite**

```bash
uv run pytest tests/ -v
```

Expected: all tests PASS (writer + classifier).

- [ ] **Step 2: Verify CLI help**

```bash
uv run python extract_lineage.py --help
```

Expected: help text showing all 5 arguments (`--server`, `--site`, `--token-name`, `--token-value`, `--anthropic-key`).

- [ ] **Step 3: Commit if any fixes were needed**

```bash
git add -A
git commit -m "fix: resolve any test or import issues"
```

---

## Task 8: Smoke Test Against Tableau Server

> This task requires real credentials. Run manually.

- [ ] **Step 1: Run against Tableau Server**

```bash
uv run python extract_lineage.py \
  --server https://your-tableau-server.com \
  --site "" \
  --token-name your-token-name \
  --token-value your-token-value \
  --anthropic-key sk-ant-xxxx
```

- [ ] **Step 2: Verify lineage.csv**

Open `default/lineage.csv` and check:
- All 17 columns present
- `workbook_id` and `workbook_url` are populated
- `sheet` column contains worksheet names (not blank)
- `db_type`, `server`, `table`, `field_name` are populated for live-connection workbooks
- Extract-based workbooks show original DB type (not `hyper`)
- No row contains only empty strings across db_type + server + table

- [ ] **Step 3: Verify classification.csv**

Open `default/classification.csv` and check:
- One row per workbook (not one per sheet)
- `business_summary` is a readable English sentence
- `pii` is `Yes` or `No`
- `regulatory_label` contains a real framework (e.g., `FCA`, `GDPR`)
- `regulatory_risk` is `High`, `Medium`, or `Low`

- [ ] **Step 4: Verify logging output**

Logging should show:
- `Authenticated to ...`
- `Found N workbooks`
- Per workbook: `Processing workbook: ...`
- Per sheet: `Sheet: ... — N fields used`
- Per workbook: `Classifying workbook: ...`
- `Wrote N rows to default/lineage.csv`
- `Wrote N rows to default/classification.csv`
- `Done. Output: default/`
