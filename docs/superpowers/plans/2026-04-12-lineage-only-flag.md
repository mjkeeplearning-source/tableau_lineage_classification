# Lineage-Only Flag Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add a per-environment `lineage_only` config flag that skips Claude classification and only produces `lineage.csv`.

**Architecture:** `lineage_only` is read from each environment entry in `config.yaml` and passed through `active_sites()` in `config.py`. In `extract_lineage.py`, `run_site()` returns early after Phase 1 when the flag is set.

**Tech Stack:** Python, PyYAML, pytest, uv

---

### Task 1: Pass `lineage_only` through `config.py`

**Files:**
- Modify: `config.py`
- Test: `tests/test_config.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config.py`:

```python
import pytest
from config import active_sites


def _base_config(lineage_only=None):
    env = {
        "name": "prod",
        "server": "https://tableau.example.com",
        "sites": [
            {"site_id": "", "token_name": "tok", "token_value": "val"},
        ],
    }
    if lineage_only is not None:
        env["lineage_only"] = lineage_only
    return {
        "active_environments": ["prod"],
        "environments": [env],
    }


def test_active_sites_lineage_only_true():
    config = _base_config(lineage_only=True)
    sites = active_sites(config)
    assert sites[0]["lineage_only"] is True


def test_active_sites_lineage_only_false():
    config = _base_config(lineage_only=False)
    sites = active_sites(config)
    assert sites[0]["lineage_only"] is False


def test_active_sites_lineage_only_defaults_to_false():
    config = _base_config()  # no lineage_only key
    sites = active_sites(config)
    assert sites[0]["lineage_only"] is False
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
uv run pytest tests/test_config.py -v
```

Expected: 3 failures — `KeyError: 'lineage_only'` or similar.

- [ ] **Step 3: Add `lineage_only` to `active_sites()` in `config.py`**

Change the `result.append(...)` block to:

```python
result.append({
    "env_name": env["name"],
    "server": env["server"],
    "site_id": site.get("site_id", ""),
    "token_name": site["token_name"],
    "token_value": site["token_value"],
    "lineage_only": env.get("lineage_only", False),
})
```

- [ ] **Step 4: Run tests to confirm they pass**

```bash
uv run pytest tests/test_config.py -v
```

Expected: 3 tests pass.

- [ ] **Step 5: Commit**

```bash
git add config.py tests/test_config.py
git commit -m "feat: pass lineage_only flag through active_sites()"
```

---

### Task 2: Skip classification in `run_site()` when `lineage_only` is set

**Files:**
- Modify: `extract_lineage.py`
- Test: `tests/test_extract_lineage.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `tests/test_extract_lineage.py`:

```python
import os
import pytest
from unittest.mock import MagicMock, patch, call


def _site(lineage_only=False):
    return {
        "server": "https://tableau.example.com",
        "site_id": "",
        "token_name": "tok",
        "token_value": "val",
        "env_name": "prod",
        "lineage_only": lineage_only,
    }


def _fake_workbook(wb_id="wb-1"):
    wb = MagicMock()
    wb.id = wb_id
    return wb


@patch("extract_lineage.write_csv")
@patch("extract_lineage.write_json")
@patch("extract_lineage.classify_workbook")
@patch("extract_lineage.build_classifier_json", return_value={"workbook": "WB", "workbook_id": "wb-1", "server_url": "", "site_id": "", "site_name": "", "workbook_url": "", "project": ""})
@patch("extract_lineage.filter_lineage_rows", return_value=[{"field": "x"}])
@patch("extract_lineage.fetch_workbook_lineage", return_value=[{"field": "x"}])
@patch("extract_lineage.fetch_all_workbooks", return_value=[_fake_workbook()])
@patch("extract_lineage.get_site_name", return_value="Default")
@patch("extract_lineage.resolve_output_folder", return_value="prod/default")
@patch("extract_lineage.authenticate")
def test_run_site_lineage_only_skips_classification(
    mock_auth, mock_folder, mock_site_name,
    mock_workbooks, mock_lineage, mock_filter,
    mock_build_json, mock_classify, mock_write_json, mock_write_csv
):
    from extract_lineage import run_site
    run_site(_site(lineage_only=True), api_key="sk-test")

    mock_classify.assert_not_called()
    mock_write_json.assert_not_called()
    # lineage.csv must still be written
    assert any("lineage.csv" in str(c) for c in mock_write_csv.call_args_list)
    # classification.csv must NOT be written
    assert not any("classification.csv" in str(c) for c in mock_write_csv.call_args_list)


@patch("extract_lineage.write_csv")
@patch("extract_lineage.write_json")
@patch("extract_lineage.classify_workbook", return_value={"summary": "ok", "pii": "N", "regulatory": "N", "confidence": "High", "rationale": ""})
@patch("extract_lineage.build_classifier_json", return_value={"workbook": "WB", "workbook_id": "wb-1", "server_url": "", "site_id": "", "site_name": "", "workbook_url": "", "project": ""})
@patch("extract_lineage.filter_lineage_rows", return_value=[{"field": "x"}])
@patch("extract_lineage.fetch_workbook_lineage", return_value=[{"field": "x"}])
@patch("extract_lineage.fetch_all_workbooks", return_value=[_fake_workbook()])
@patch("extract_lineage.get_site_name", return_value="Default")
@patch("extract_lineage.resolve_output_folder", return_value="prod/default")
@patch("extract_lineage.authenticate")
def test_run_site_full_pipeline_when_lineage_only_false(
    mock_auth, mock_folder, mock_site_name,
    mock_workbooks, mock_lineage, mock_filter,
    mock_build_json, mock_classify, mock_write_json, mock_write_csv
):
    from extract_lineage import run_site
    run_site(_site(lineage_only=False), api_key="sk-test")

    mock_classify.assert_called_once()
    assert any("classification.csv" in str(c) for c in mock_write_csv.call_args_list)
```

- [ ] **Step 2: Run tests to confirm they fail**

```bash
uv run pytest tests/test_extract_lineage.py -v
```

Expected: both tests fail — `run_site` always runs Phase 2 regardless of flag.

- [ ] **Step 3: Add early return to `run_site()` in `extract_lineage.py`**

After the `write_csv` call for `lineage.csv`, add:

```python
write_csv(all_lineage_rows, os.path.join(output_folder, "lineage.csv"), LINEAGE_FIELDS)

if site["lineage_only"]:
    log.info("lineage_only=true — skipping classification")
    return
```

Leave the rest of `run_site()` (Phase 2) unchanged.

- [ ] **Step 4: Run new tests to confirm they pass**

```bash
uv run pytest tests/test_extract_lineage.py -v
```

Expected: 2 tests pass.

- [ ] **Step 5: Run full test suite to confirm no regressions**

```bash
uv run pytest tests/ -v
```

Expected: all tests pass.

- [ ] **Step 6: Commit**

```bash
git add extract_lineage.py tests/test_extract_lineage.py
git commit -m "feat: skip classification when lineage_only=true"
```

---

### Task 3: Update `config.example.yaml` with the new flag

**Files:**
- Modify: `config.example.yaml`

- [ ] **Step 1: Add `lineage_only` to both environments in `config.example.yaml`**

```yaml
anthropic_key: sk-ant-xxxx

active_environments:
  - prod

environments:
  - name: prod
    lineage_only: false
    server: https://tableau.company.com
    sites:
      - site_id: ""
        token_name: my-token
        token_value: xxxx
      - site_id: sales
        token_name: my-token
        token_value: xxxx
  - name: dev
    lineage_only: true
    server: https://tableau-dev.company.com
    sites:
      - site_id: ""
        token_name: dev-token
        token_value: xxxx
```

- [ ] **Step 2: Commit**

```bash
git add config.example.yaml
git commit -m "docs: add lineage_only flag to config.example.yaml"
```
