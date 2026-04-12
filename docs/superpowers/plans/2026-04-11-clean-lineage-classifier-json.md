# Clean Lineage + Classifier JSON Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Separate lineage output (DB columns only) from classifier input (all fields + extracted semantics), saving per-workbook JSON files for auditability and rerun.

**Architecture:** Add `filter_lineage_rows`, `build_classifier_json`, `write_json`, and `workbook_json_path` to `writer.py`. Update `build_prompt` in `classifier.py` to accept a JSON dict (semantics pre-extracted). Wire everything in `extract_lineage.py`. No changes to output CSV schemas.

**Tech Stack:** Python, uv, pytest, json stdlib

---

## File Map

| File | Change |
|---|---|
| `writer.py` | Add `filter_lineage_rows`, `build_classifier_json`, `write_json`, `workbook_json_path` |
| `classifier.py` | Update `build_prompt(workbook_json)` and `classify_workbook(workbook_json, api_key)` |
| `extract_lineage.py` | Use new writer functions; pass JSON dict to classifier |
| `tests/test_writer.py` | Add tests for 4 new writer functions |
| `tests/test_classifier.py` | Update `build_prompt` tests to use JSON dict input |
| `tests/test_tableau_integration.py` | Update `all_classifications` fixture to use `build_classifier_json` |

---

## Task 1: `filter_lineage_rows` in writer.py

Clean lineage = only `ColumnField` rows that have a real upstream table.

**Files:**
- Modify: `writer.py`
- Test: `tests/test_writer.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_writer.py`:

```python
def test_filter_lineage_rows_keeps_column_fields_with_table():
    from writer import filter_lineage_rows
    rows = [
        {"field_type": "ColumnField", "table": "customers"},
        {"field_type": "CalculatedField", "table": ""},
        {"field_type": "ColumnField", "table": ""},
        {"field_type": "DatasourceField", "table": "orders"},
    ]
    result = filter_lineage_rows(rows)
    assert len(result) == 1
    assert result[0]["table"] == "customers"


def test_filter_lineage_rows_empty_input():
    from writer import filter_lineage_rows
    assert filter_lineage_rows([]) == []


def test_filter_lineage_rows_all_calculated_returns_empty():
    from writer import filter_lineage_rows
    rows = [
        {"field_type": "CalculatedField", "table": ""},
        {"field_type": "CalculatedField", "table": ""},
    ]
    assert filter_lineage_rows(rows) == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_writer.py::test_filter_lineage_rows_keeps_column_fields_with_table tests/test_writer.py::test_filter_lineage_rows_empty_input tests/test_writer.py::test_filter_lineage_rows_all_calculated_returns_empty -v
```

Expected: FAIL with `ImportError: cannot import name 'filter_lineage_rows'`

- [ ] **Step 3: Implement `filter_lineage_rows` in writer.py**

Add after `write_csv`:

```python
def filter_lineage_rows(rows: list[dict]) -> list[dict]:
    """Return only direct DB column rows — ColumnField with a real upstream table."""
    return [r for r in rows if r.get("field_type") == "ColumnField" and r.get("table")]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_writer.py::test_filter_lineage_rows_keeps_column_fields_with_table tests/test_writer.py::test_filter_lineage_rows_empty_input tests/test_writer.py::test_filter_lineage_rows_all_calculated_returns_empty -v
```

Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add writer.py tests/test_writer.py
git commit -m "feat: add filter_lineage_rows — clean lineage to ColumnField+table only"
```

---

## Task 2: `build_classifier_json` in writer.py

Builds a structured dict per workbook with all fields (including calculated) and pre-extracted formula semantics.

**Files:**
- Modify: `writer.py`
- Test: `tests/test_writer.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_writer.py`:

```python
def _sample_rows():
    return [
        {
            "server_url": "https://tableau.example.com/",
            "site_id": "mysite",
            "site_name": "My Site",
            "workbook_id": "abcd-1234",
            "workbook_url": "https://tableau.example.com/#/workbooks/abcd-1234",
            "workbook": "Mortgage Approvals",
            "project": "Retail Banking",
            "sheet": "Monthly Summary",
            "datasource": "loans_ds",
            "db_type": "snowflake",
            "server": "bank.snowflakecomputing.com",
            "port": "443",
            "schema": "retail",
            "table": "mortgage_applications",
            "field_name": "Customer NI Number",
            "field_description": "National Insurance number",
            "field_formula": "",
            "field_type": "ColumnField",
            "field_role": "Dimension",
        },
        {
            "server_url": "https://tableau.example.com/",
            "site_id": "mysite",
            "site_name": "My Site",
            "workbook_id": "abcd-1234",
            "workbook_url": "https://tableau.example.com/#/workbooks/abcd-1234",
            "workbook": "Mortgage Approvals",
            "project": "Retail Banking",
            "sheet": "Monthly Summary",
            "datasource": "loans_ds",
            "db_type": "snowflake",
            "server": "bank.snowflakecomputing.com",
            "port": "443",
            "schema": "retail",
            "table": "",
            "field_name": "Affordability Risk",
            "field_description": "Risk band based on LTV ratio",
            "field_formula": "IF [LTV Ratio] > 0.9 THEN 'High' ELSE 'Low' END",
            "field_type": "CalculatedField",
            "field_role": "Dimension",
        },
    ]


def test_build_classifier_json_returns_workbook_metadata():
    from writer import build_classifier_json
    result = build_classifier_json(_sample_rows())
    assert result["workbook"] == "Mortgage Approvals"
    assert result["project"] == "Retail Banking"
    assert result["workbook_id"] == "abcd-1234"


def test_build_classifier_json_collects_sheets_tables_schemas():
    from writer import build_classifier_json
    result = build_classifier_json(_sample_rows())
    assert "Monthly Summary" in result["sheets"]
    assert "mortgage_applications" in result["tables"]
    assert "retail" in result["schemas"]
    assert "snowflake" in result["db_types"]


def test_build_classifier_json_includes_all_field_types():
    from writer import build_classifier_json
    result = build_classifier_json(_sample_rows())
    assert "Customer NI Number" in result["fields"]
    assert "Affordability Risk" in result["fields"]


def test_build_classifier_json_column_field_has_no_semantics():
    from writer import build_classifier_json
    result = build_classifier_json(_sample_rows())
    field = result["fields"]["Customer NI Number"]
    assert field["type"] == "ColumnField"
    assert field["semantics"] is None


def test_build_classifier_json_calculated_field_has_extracted_semantics():
    from writer import build_classifier_json
    result = build_classifier_json(_sample_rows())
    field = result["fields"]["Affordability Risk"]
    assert field["type"] == "CalculatedField"
    sem = field["semantics"]
    assert sem is not None
    assert "LTV Ratio" in sem["references"]
    assert "High" in sem["outputs"]
    assert any("0.9" in t for t in sem["thresholds"])


def test_build_classifier_json_deduplicates_fields():
    from writer import build_classifier_json
    rows = _sample_rows() + [_sample_rows()[0]]  # duplicate first row
    result = build_classifier_json(rows)
    assert list(result["fields"].keys()).count("Customer NI Number") == 1
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_writer.py -k "build_classifier_json" -v
```

Expected: FAIL with `ImportError: cannot import name 'build_classifier_json'`

- [ ] **Step 3: Implement `build_classifier_json` in writer.py**

Add import at top of `writer.py`:

```python
from classifier import extract_formula_semantics
```

Add function after `filter_lineage_rows`:

```python
def build_classifier_json(workbook_rows: list[dict]) -> dict:
    """Build structured classifier input from raw lineage rows for one workbook.

    All fields are included (not just ColumnFields). Calculated field formulas
    are replaced with extracted semantics. Result is saved as JSON for auditability.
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
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_writer.py -k "build_classifier_json" -v
```

Expected: all 6 PASS

- [ ] **Step 5: Commit**

```bash
git add writer.py tests/test_writer.py
git commit -m "feat: add build_classifier_json — structured workbook dict with extracted semantics"
```

---

## Task 3: `write_json` and `workbook_json_path` in writer.py

Persist classifier JSON to `<output_folder>/workbooks/<name>_<last4>.json`.

**Files:**
- Modify: `writer.py`
- Test: `tests/test_writer.py`

- [ ] **Step 1: Write the failing tests**

Add to `tests/test_writer.py`:

```python
def test_workbook_json_path_format(tmp_path):
    from writer import workbook_json_path
    path = workbook_json_path(str(tmp_path), "Mortgage Approvals", "abcd-ef12-3456")
    assert path.endswith("Mortgage_Approvals_3456.json")
    assert "workbooks" in path


def test_workbook_json_path_sanitises_special_chars(tmp_path):
    from writer import workbook_json_path
    path = workbook_json_path(str(tmp_path), "Sales & Revenue: Q1", "xxxx-yyyy-1234")
    filename = os.path.basename(path)
    assert filename == "Sales___Revenue__Q1_1234.json"


def test_write_json_creates_file(tmp_path):
    from writer import write_json
    path = str(tmp_path / "workbooks" / "test.json")
    write_json({"key": "value"}, path)
    assert os.path.exists(path)


def test_write_json_content_is_valid(tmp_path):
    import json
    from writer import write_json
    path = str(tmp_path / "workbooks" / "test.json")
    data = {"workbook": "Sales", "fields": {"Revenue": {"type": "Measure"}}}
    write_json(data, path)
    with open(path, encoding="utf-8") as f:
        loaded = json.load(f)
    assert loaded["workbook"] == "Sales"


def test_write_json_creates_parent_dirs(tmp_path):
    from writer import write_json
    path = str(tmp_path / "deep" / "nested" / "file.json")
    write_json({"x": 1}, path)
    assert os.path.exists(path)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_writer.py -k "write_json or workbook_json_path" -v
```

Expected: FAIL with `ImportError`

- [ ] **Step 3: Implement `write_json` and `workbook_json_path` in writer.py**

Add `import json` and `import re` to the top of `writer.py` (alongside existing imports).

Add functions after `build_classifier_json`:

```python
def workbook_json_path(output_folder: str, workbook_name: str, workbook_id: str) -> str:
    """Return path for the per-workbook classifier JSON file."""
    safe = re.sub(r'[^\w]+', '_', workbook_name).strip('_')
    filename = f"{safe}_{workbook_id[-4:]}.json"
    return os.path.join(output_folder, "workbooks", filename)


def write_json(data: dict, path: str) -> None:
    """Write a dict to a JSON file, creating parent directories as needed."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
    log.info("Wrote %s", path)
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_writer.py -k "write_json or workbook_json_path" -v
```

Expected: all 5 PASS

- [ ] **Step 5: Run full test_writer.py to confirm no regressions**

```bash
uv run pytest tests/test_writer.py -v
```

Expected: all tests PASS

- [ ] **Step 6: Commit**

```bash
git add writer.py tests/test_writer.py
git commit -m "feat: add write_json and workbook_json_path for per-workbook classifier JSON files"
```

---

## Task 4: Update `build_prompt` and `classify_workbook` in classifier.py to accept JSON dict

`build_prompt` currently accepts `list[dict]` (raw lineage rows). Change it to accept the pre-built JSON dict from `build_classifier_json`. Semantics are already extracted — no need to call `extract_formula_semantics` inside `build_prompt`.

**Files:**
- Modify: `classifier.py`
- Modify: `tests/test_classifier.py`

- [ ] **Step 1: Update existing tests in test_classifier.py to use JSON dict input**

Replace the `_sample_rows()` helper and all `build_prompt` tests in `tests/test_classifier.py` with:

```python
def _sample_json():
    return {
        "server_url": "https://tableau.example.com/",
        "site_id": "mysite",
        "site_name": "My Site",
        "workbook_id": "abcd-1234",
        "workbook_url": "https://tableau.example.com/#/workbooks/abcd-1234",
        "workbook": "Mortgage Approvals",
        "project": "Retail Banking",
        "sheets": ["Monthly Summary"],
        "tables": ["mortgage_applications"],
        "schemas": ["retail"],
        "db_types": ["snowflake"],
        "fields": {
            "Customer NI Number": {
                "type": "ColumnField",
                "role": "Dimension",
                "description": "National Insurance number of the mortgage applicant",
                "semantics": None,
            },
            "Approved Mortgage Amount": {
                "type": "ColumnField",
                "role": "Measure",
                "description": "Total mortgage value approved for the applicant",
                "semantics": None,
            },
            "Affordability Risk": {
                "type": "CalculatedField",
                "role": "Dimension",
                "description": "Risk band based on LTV ratio",
                "semantics": {
                    "references": ["LTV Ratio"],
                    "outputs": ["High", "Low"],
                    "thresholds": ["> 0.9"],
                    "patterns": ["IF/THEN"],
                },
            },
        },
    }


def test_build_prompt_contains_workbook_name():
    prompt = build_prompt(_sample_json())
    assert "Mortgage Approvals" in prompt


def test_build_prompt_contains_table_name():
    prompt = build_prompt(_sample_json())
    assert "mortgage_applications" in prompt


def test_build_prompt_contains_field_name():
    prompt = build_prompt(_sample_json())
    assert "Customer NI Number" in prompt


def test_build_prompt_contains_field_description():
    prompt = build_prompt(_sample_json())
    assert "National Insurance number" in prompt


def test_build_prompt_separates_dimensions():
    prompt = build_prompt(_sample_json())
    assert "Dimensions" in prompt
    assert "Customer NI Number" in prompt.split("Dimensions")[1].split("Measures")[0]


def test_build_prompt_separates_measures():
    prompt = build_prompt(_sample_json())
    assert "Measures" in prompt
    assert "Approved Mortgage Amount" in prompt.split("Measures")[1]


def test_build_prompt_includes_calculated_field_semantics():
    prompt = build_prompt(_sample_json())
    assert "Calculated Fields" in prompt
    assert "Affordability Risk" in prompt
    assert "LTV Ratio" in prompt
    assert "High" in prompt


def test_build_prompt_contains_uk_bank_context():
    prompt = build_prompt(_sample_json())
    assert "UK" in prompt or "bank" in prompt.lower()
```

- [ ] **Step 2: Run updated tests to verify they fail**

```bash
uv run pytest tests/test_classifier.py -k "build_prompt" -v
```

Expected: FAIL — `build_prompt` still expects `list[dict]`, not a dict

- [ ] **Step 3: Update `build_prompt` and `classify_workbook` in classifier.py**

Replace the entire `build_prompt` function with:

```python
def build_prompt(workbook_json: dict) -> str:
    """Build a classification prompt from a workbook JSON dict.

    Separates fields into Dimensions, Measures, and Calculated Fields.
    Semantics are already extracted in the JSON — no formula parsing here.
    """
    sheets = workbook_json.get("sheets", [])
    tables = workbook_json.get("tables", [])
    schemas = workbook_json.get("schemas", [])
    db_types = workbook_json.get("db_types", [])
    fields = workbook_json.get("fields", {})

    dimensions, measures, calculated = [], [], []
    for name, meta in sorted(fields.items()):
        if meta["type"] == "CalculatedField":
            parts = []
            if meta["description"]:
                parts.append(meta["description"])
            sem = meta.get("semantics") or {}
            if sem.get("references"):
                parts.append(f"references: {', '.join(sem['references'])}")
            if sem.get("outputs"):
                parts.append(f"outputs: {', '.join(sem['outputs'])}")
            if sem.get("thresholds"):
                parts.append(f"thresholds: {', '.join(sem['thresholds'])}")
            if sem.get("patterns"):
                parts.append(f"pattern: {', '.join(sem['patterns'])}")
            detail = " | ".join(parts)
            calculated.append(f"  - {name} — {detail}" if detail else f"  - {name}")
        elif meta["role"] == "Measure":
            measures.append(_field_line(name, meta["description"]))
        else:
            dimensions.append(_field_line(name, meta["description"]))

    sections = (
        f"Workbook: {workbook_json['workbook']}\n"
        f"Project: {workbook_json['project']}\n"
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
```

Update `classify_workbook` signature — change `workbook_rows: list[dict]` to `workbook_json: dict` and update the body:

```python
def classify_workbook(workbook_json: dict, api_key: str) -> dict:
    """Call Claude to classify a workbook. Returns classification dict."""
    wb_name = workbook_json["workbook"]
    log.info("Classifying workbook: %s", wb_name)

    client = Anthropic(api_key=api_key)
    prompt = build_prompt(workbook_json)

    log.debug("LLM prompt for %s:\nSYSTEM: %s\nUSER: %s", wb_name, _SYSTEM_PROMPT, prompt)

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

    log.debug("LLM response for %s:\n%s", wb_name, raw)
    return parse_classification(raw)
```

- [ ] **Step 4: Run classifier tests to verify they pass**

```bash
uv run pytest tests/test_classifier.py -v
```

Expected: all PASS (build_prompt tests + extract_formula_semantics tests + parse_classification tests)

- [ ] **Step 5: Commit**

```bash
git add classifier.py tests/test_classifier.py
git commit -m "feat: update build_prompt and classify_workbook to accept workbook JSON dict"
```

---

## Task 5: Wire it all together in extract_lineage.py and update integration tests

**Files:**
- Modify: `extract_lineage.py`
- Modify: `tests/test_tableau_integration.py`

- [ ] **Step 1: Update imports in extract_lineage.py**

Replace the existing `from writer import ...` line with:

```python
from writer import (
    CLASSIFICATION_FIELDS, LINEAGE_FIELDS,
    build_classifier_json, filter_lineage_rows,
    resolve_output_folder, workbook_json_path,
    write_csv, write_json,
)
```

- [ ] **Step 2: Update `run_site` in extract_lineage.py**

Replace the body of `run_site` with:

```python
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
```

- [ ] **Step 3: Update `all_classifications` fixture in test_tableau_integration.py**

Replace:

```python
@pytest.fixture(scope="module")
def all_classifications(all_lineage, site_config):
    from classifier import classify_workbook
    _, api_key = site_config
    return {
        name: classify_workbook(rows, api_key)
        for name, rows in all_lineage.items()
        if rows
    }
```

With:

```python
@pytest.fixture(scope="module")
def all_classifications(all_lineage, site_config):
    from classifier import classify_workbook
    from writer import build_classifier_json
    _, api_key = site_config
    return {
        name: classify_workbook(build_classifier_json(rows), api_key)
        for name, rows in all_lineage.items()
        if rows
    }
```

- [ ] **Step 4: Run unit tests to confirm no regressions**

```bash
uv run pytest tests/test_writer.py tests/test_classifier.py -v
```

Expected: all PASS

- [ ] **Step 5: Run integration tests against real Tableau + Claude**

```bash
uv run pytest tests/test_tableau_integration.py -v
```

Expected: all PASS

- [ ] **Step 6: Run end-to-end and verify output**

```bash
uv run python extract_lineage.py
```

Check:
- `prod/<site>/lineage.csv` — only ColumnField rows, no calculated fields
- `prod/<site>/workbooks/` — one JSON file per workbook, named `<Name>_<last4>.json`
- `prod/<site>/classification.csv` — unchanged format, one row per workbook

- [ ] **Step 7: Commit**

```bash
git add extract_lineage.py tests/test_tableau_integration.py
git commit -m "feat: wire clean lineage + per-workbook classifier JSON into pipeline"
```

---

## Task 6: Update CLAUDE.md

- [ ] **Step 1: Update CLAUDE.md project status and output structure**

In `CLAUDE.md`, update the Output Structure section to:

```
<env>/
  <site>/
    lineage.csv          ← one row per workbook × sheet × table × field (ColumnFields only)
    classification.csv   ← one row per workbook (AI-generated)
    workbooks/
      <Name>_<last4>.json  ← per-workbook classifier input (all fields + extracted semantics)
```

Add a new row to the Key Design Decisions table:

```
| **Clean lineage** | `lineage.csv` contains only `ColumnField` rows with a real upstream table. Calculated fields, group fields, bin fields are excluded — they go into the per-workbook classifier JSON instead |
| **Per-workbook classifier JSON** | `workbooks/<Name>_<last4>.json` saved per workbook. Contains all fields (including calculated) with formula semantics pre-extracted. Used as input to Claude and as an audit trail |
```

Update the Post-Completion Additions section to include this work, and update the Implementation Status table to add a row for this feature.

- [ ] **Step 2: Commit**

```bash
git add CLAUDE.md
git commit -m "docs: update CLAUDE.md — clean lineage + per-workbook JSON output"
```
