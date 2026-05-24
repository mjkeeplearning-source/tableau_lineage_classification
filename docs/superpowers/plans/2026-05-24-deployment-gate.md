# Deployment Gate Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:subagent-driven-development` to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

> **Execution approach:** Subagent-Driven (chosen). Implementation deferred — start by invoking `superpowers:subagent-driven-development` in a new session.

**Goal:** Build a single CLI command that gates Tableau workbook deployments from DEV to PROD — rejecting on PII/regulatory classification or duplicate table lineage — then performs the actual TSC download/publish and updates the PROD inventory.

**Architecture:** Three new modules (`inventory.py`, `deployer.py`, `deploy_gate.py`) plus small additions to `config.py` and `tableau.py`. All existing modules are reused unchanged except for those two additions. JSON is written to stdout; exit code 0 = deployed, 1 = rejected or error.

**Tech Stack:** Python, `tableauserverclient` (TSC, already installed), `anthropic` SDK (already installed), stdlib `csv`, `json`, `tempfile`, `urllib.parse`.

---

## File Map

| File | Action | Responsibility |
|---|---|---|
| `config.py` | Modify | Add `find_env_by_server()`, `find_deployment_target()` |
| `tableau.py` | Modify | Add `get_workbook_by_id()` |
| `inventory.py` | Create | Load PROD CSVs, run gate checks, append rows on success |
| `deployer.py` | Create | TSC download + publish |
| `deploy_gate.py` | Create | CLI entry point — orchestrates the full pipeline |
| `tests/test_config_deploy.py` | Create | Unit tests for new config functions |
| `tests/test_tableau_deploy.py` | Create | Unit tests for `get_workbook_by_id` |
| `tests/test_inventory.py` | Create | Unit tests for all inventory functions |
| `tests/test_deployer.py` | Create | Unit tests for deployer functions |
| `tests/test_deploy_gate.py` | Create | Unit tests for `parse_workbook_url` |
| `config.example.yaml` | Modify | Add `deployment:` block |

---

## Task 1: Config helpers — `find_env_by_server` + `find_deployment_target`

**Files:**
- Modify: `config.py`
- Create: `tests/test_config_deploy.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_config_deploy.py`:

```python
import pytest
from config import find_deployment_target, find_env_by_server

_CONFIG = {
    "deployment": {"target_env": "prod", "target_site_id": ""},
    "environments": [
        {
            "name": "dev",
            "server": "https://tableau-dev.company.com",
            "sites": [
                {"site_id": "", "token_name": "dev-tok", "token_value": "dev-val"},
                {"site_id": "sales", "token_name": "dev-tok2", "token_value": "dev-val2"},
            ],
        },
        {
            "name": "prod",
            "server": "https://tableau.company.com",
            "sites": [
                {"site_id": "", "token_name": "prod-tok", "token_value": "prod-val"},
            ],
        },
    ],
}


def test_find_env_by_server_default_site():
    result = find_env_by_server(_CONFIG, "https://tableau-dev.company.com", "")
    assert result["env_name"] == "dev"
    assert result["token_name"] == "dev-tok"
    assert result["site_id"] == ""


def test_find_env_by_server_named_site():
    result = find_env_by_server(_CONFIG, "https://tableau-dev.company.com", "sales")
    assert result["env_name"] == "dev"
    assert result["token_name"] == "dev-tok2"
    assert result["site_id"] == "sales"


def test_find_env_by_server_not_found():
    with pytest.raises(ValueError, match="No environment found"):
        find_env_by_server(_CONFIG, "https://unknown.company.com", "")


def test_find_env_by_server_site_not_found():
    with pytest.raises(ValueError, match="No environment found"):
        find_env_by_server(_CONFIG, "https://tableau-dev.company.com", "nonexistent")


def test_find_deployment_target():
    result = find_deployment_target(_CONFIG)
    assert result["env_name"] == "prod"
    assert result["server"] == "https://tableau.company.com"
    assert result["token_name"] == "prod-tok"


def test_find_deployment_target_missing_key():
    with pytest.raises(ValueError, match="deployment.target_env not set"):
        find_deployment_target({})


def test_find_deployment_target_env_not_found():
    config = {
        "deployment": {"target_env": "staging", "target_site_id": ""},
        "environments": [{"name": "prod", "server": "https://x.com", "sites": []}],
    }
    with pytest.raises(ValueError, match="not found in config"):
        find_deployment_target(config)
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_config_deploy.py -v
```

Expected: `ImportError` or `AttributeError` — functions don't exist yet.

- [ ] **Step 3: Implement the functions in `config.py`**

Add to the bottom of `config.py` (after existing functions):

```python
from urllib.parse import urlparse


def find_env_by_server(config: dict, server_url: str, site_id: str) -> dict:
    """Return credentials for the environment matching server_url and site_id."""
    host = urlparse(server_url).netloc
    for env in config.get("environments", []):
        if urlparse(env["server"]).netloc != host:
            continue
        for site in env.get("sites", []):
            if site.get("site_id", "") == site_id:
                return {
                    "env_name": env["name"],
                    "server": env["server"],
                    "site_id": site.get("site_id", ""),
                    "token_name": site["token_name"],
                    "token_value": site["token_value"],
                }
    raise ValueError(f"No environment found for server {server_url!r} site {site_id!r}")


def find_deployment_target(config: dict) -> dict:
    """Return credentials for the configured deployment target environment."""
    deployment = config.get("deployment", {})
    target_env = deployment.get("target_env")
    if not target_env:
        raise ValueError("deployment.target_env not set in config.yaml")
    target_site_id = deployment.get("target_site_id", "")
    for env in config.get("environments", []):
        if env["name"] != target_env:
            continue
        for site in env.get("sites", []):
            if site.get("site_id", "") == target_site_id:
                return {
                    "env_name": env["name"],
                    "server": env["server"],
                    "site_id": site.get("site_id", ""),
                    "token_name": site["token_name"],
                    "token_value": site["token_value"],
                }
    raise ValueError(f"Deployment target env={target_env!r} site={target_site_id!r} not found in config")
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_config_deploy.py -v
```

Expected: all 7 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add config.py tests/test_config_deploy.py
git commit -m "feat: add find_env_by_server and find_deployment_target to config"
```

---

## Task 2: Tableau helper — `get_workbook_by_id`

**Files:**
- Modify: `tableau.py`
- Create: `tests/test_tableau_deploy.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_tableau_deploy.py`:

```python
import pytest
from unittest.mock import MagicMock
from tableau import get_workbook_by_id


def test_get_workbook_by_id_found():
    mock_wb = MagicMock()
    mock_wb.id = "abc123"
    mock_server = MagicMock()
    mock_server.workbooks.get.return_value = ([mock_wb], MagicMock())

    result = get_workbook_by_id(mock_server, "abc123")
    assert result.id == "abc123"
    mock_server.workbooks.get.assert_called_once()


def test_get_workbook_by_id_not_found():
    mock_server = MagicMock()
    mock_server.workbooks.get.return_value = ([], MagicMock())

    with pytest.raises(ValueError, match="not found"):
        get_workbook_by_id(mock_server, "missing-id")
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_tableau_deploy.py -v
```

Expected: `ImportError` — function doesn't exist yet.

- [ ] **Step 3: Implement `get_workbook_by_id` in `tableau.py`**

Add after the existing `get_site_name` function:

```python
def get_workbook_by_id(server: TSC.Server, workbook_id: str):
    """Return WorkbookItem for the given LUID, or raise ValueError if not found."""
    req = TSC.RequestOptions()
    req.filter.add(
        TSC.Filter(TSC.RequestOptions.Field.Id, TSC.RequestOptions.Operator.Equals, workbook_id)
    )
    workbooks, _ = server.workbooks.get(req)
    if not workbooks:
        raise ValueError(f"Workbook {workbook_id!r} not found on server")
    return workbooks[0]
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_tableau_deploy.py -v
```

Expected: both tests PASS.

- [ ] **Step 5: Commit**

```bash
git add tableau.py tests/test_tableau_deploy.py
git commit -m "feat: add get_workbook_by_id to tableau module"
```

---

## Task 3: Inventory gate checks — `load_lineage`, `check_pii_regulatory`, `check_table_overlap`

**Files:**
- Create: `inventory.py`
- Create: `tests/test_inventory.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_inventory.py`:

```python
import csv
import os
import pytest
from inventory import check_pii_regulatory, check_table_overlap, load_lineage


# --- load_lineage ---

def test_load_lineage_missing_raises(tmp_path):
    with pytest.raises(FileNotFoundError, match="extract_lineage.py"):
        load_lineage(str(tmp_path))


def test_load_lineage_returns_rows(tmp_path):
    p = tmp_path / "lineage.csv"
    p.write_text("workbook_id,workbook,schema,table\nprod1,Rpt,dbo,orders\n")
    rows = load_lineage(str(tmp_path))
    assert len(rows) == 1
    assert rows[0]["workbook"] == "Rpt"


# --- check_pii_regulatory ---

def test_check_pii_rejected():
    c = {
        "pii": "Yes", "pii_reason": "Has NI numbers",
        "regulatory": "No", "regulatory_label": "", "regulatory_risk": "Low", "regulatory_reason": "",
    }
    result = check_pii_regulatory(c)
    assert len(result) == 1
    assert result[0] == {"rule": "pii", "reason": "Has NI numbers"}


def test_check_regulatory_rejected():
    c = {
        "pii": "No", "pii_reason": "",
        "regulatory": "Yes", "regulatory_label": "GDPR", "regulatory_risk": "High",
        "regulatory_reason": "Stores personal data",
    }
    result = check_pii_regulatory(c)
    assert len(result) == 1
    assert result[0] == {
        "rule": "regulatory", "label": "GDPR", "risk": "High", "reason": "Stores personal data",
    }


def test_check_both_rejected():
    c = {
        "pii": "Yes", "pii_reason": "SSN present",
        "regulatory": "Yes", "regulatory_label": "FCA", "regulatory_risk": "High",
        "regulatory_reason": "Trading data",
    }
    result = check_pii_regulatory(c)
    assert len(result) == 2
    rules = {r["rule"] for r in result}
    assert rules == {"pii", "regulatory"}


def test_check_neither_rejected():
    c = {
        "pii": "No", "pii_reason": "",
        "regulatory": "No", "regulatory_label": "", "regulatory_risk": "Low", "regulatory_reason": "",
    }
    assert check_pii_regulatory(c) == []


# --- check_table_overlap ---

_DEV_ROWS = [
    {"field_type": "ColumnField", "schema": "dbo", "table": "customers",
     "workbook_id": "dev1", "workbook": "New", "workbook_url": "http://dev/wb/dev1"},
    {"field_type": "ColumnField", "schema": "dbo", "table": "orders",
     "workbook_id": "dev1", "workbook": "New", "workbook_url": "http://dev/wb/dev1"},
]

_PROD_LINEAGE_MATCH = [
    {"workbook_id": "prod1", "workbook": "Old Report", "workbook_url": "http://prod/wb/1",
     "schema": "dbo", "table": "customers", "field_type": "ColumnField"},
    {"workbook_id": "prod1", "workbook": "Old Report", "workbook_url": "http://prod/wb/1",
     "schema": "dbo", "table": "orders", "field_type": "ColumnField"},
]

_PROD_LINEAGE_NO_MATCH = [
    {"workbook_id": "prod1", "workbook": "Other", "workbook_url": "http://prod/wb/1",
     "schema": "dbo", "table": "accounts", "field_type": "ColumnField"},
]


def test_check_table_overlap_exact_match():
    result = check_table_overlap(_DEV_ROWS, _PROD_LINEAGE_MATCH, "http://prod", "")
    assert len(result) == 1
    assert result[0]["rule"] == "table_overlap"
    assert result[0]["conflicting_workbooks"] == [
        {"name": "Old Report", "url": "http://prod/wb/1"}
    ]


def test_check_table_overlap_no_match():
    result = check_table_overlap(_DEV_ROWS, _PROD_LINEAGE_NO_MATCH, "http://prod", "")
    assert result == []


def test_check_table_overlap_subset_not_rejected():
    # DEV has {customers, orders}; PROD has only {customers} — not an exact match
    prod = [
        {"workbook_id": "prod1", "workbook": "Old", "workbook_url": "http://prod/wb/1",
         "schema": "dbo", "table": "customers", "field_type": "ColumnField"},
    ]
    assert check_table_overlap(_DEV_ROWS, prod, "http://prod", "") == []


def test_check_table_overlap_superset_not_rejected():
    # DEV has {customers, orders}; PROD has {customers, orders, accounts} — not an exact match
    prod = [
        {"workbook_id": "prod1", "workbook": "Old", "workbook_url": "http://prod/wb/1",
         "schema": "dbo", "table": "customers", "field_type": "ColumnField"},
        {"workbook_id": "prod1", "workbook": "Old", "workbook_url": "http://prod/wb/1",
         "schema": "dbo", "table": "orders", "field_type": "ColumnField"},
        {"workbook_id": "prod1", "workbook": "Old", "workbook_url": "http://prod/wb/1",
         "schema": "dbo", "table": "accounts", "field_type": "ColumnField"},
    ]
    assert check_table_overlap(_DEV_ROWS, prod, "http://prod", "") == []


def test_check_table_overlap_skips_non_column_fields():
    dev_rows = [
        {"field_type": "CalculatedField", "schema": "dbo", "table": "orders",
         "workbook_id": "dev1", "workbook": "New", "workbook_url": "..."},
    ]
    prod = [
        {"workbook_id": "prod1", "workbook": "Old", "workbook_url": "...",
         "schema": "dbo", "table": "orders", "field_type": "ColumnField"},
    ]
    # CalculatedField rows excluded from DEV set → empty dev_tables → no rejection
    assert check_table_overlap(dev_rows, prod, "http://prod", "") == []


def test_check_table_overlap_empty_dev_rows():
    assert check_table_overlap([], _PROD_LINEAGE_MATCH, "http://prod", "") == []
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_inventory.py -v
```

Expected: `ModuleNotFoundError: No module named 'inventory'`.

- [ ] **Step 3: Create `inventory.py` with load and gate check functions**

Create `inventory.py`:

```python
import csv
import logging
import os
from collections import defaultdict

log = logging.getLogger(__name__)


def load_lineage(folder: str) -> list[dict]:
    """Load lineage.csv from folder. Raises FileNotFoundError with remediation hint if missing."""
    path = os.path.join(folder, "lineage.csv")
    if not os.path.exists(path):
        raise FileNotFoundError(
            f"PROD inventory not found at {path}. "
            "Run extract_lineage.py with prod in active_environments first."
        )
    with open(path, newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def check_pii_regulatory(classification: dict) -> list[dict]:
    """Return rejection dicts if classification flags PII or regulatory risk."""
    rejections = []
    if classification.get("pii") == "Yes":
        rejections.append({"rule": "pii", "reason": classification.get("pii_reason", "")})
    if classification.get("regulatory") == "Yes":
        rejections.append({
            "rule": "regulatory",
            "label": classification.get("regulatory_label", ""),
            "risk": classification.get("regulatory_risk", ""),
            "reason": classification.get("regulatory_reason", ""),
        })
    return rejections


def check_table_overlap(
    dev_rows: list[dict],
    prod_lineage: list[dict],
    prod_server_url: str,
    prod_site_id: str,
) -> list[dict]:
    """Return rejection if any PROD workbook has exactly the same (schema, table) set as the DEV workbook.

    Comparison uses (schema, table) only — server hostname excluded because DEV and PROD
    databases may be on different hosts with identical schemas.
    """
    dev_tables = frozenset(
        (r["schema"], r["table"])
        for r in dev_rows
        if r.get("field_type") == "ColumnField" and r.get("table")
    )
    if not dev_tables:
        return []

    grouped = defaultdict(list)
    for row in prod_lineage:
        if row.get("table"):
            grouped[row["workbook_id"]].append(row)

    conflicts = []
    for wb_rows in grouped.values():
        prod_tables = frozenset((r["schema"], r["table"]) for r in wb_rows if r.get("table"))
        if prod_tables == dev_tables:
            first = wb_rows[0]
            conflicts.append({"name": first["workbook"], "url": first["workbook_url"]})

    if conflicts:
        return [{
            "rule": "table_overlap",
            "reason": "Exact table set already exists in PROD",
            "conflicting_workbooks": conflicts,
        }]
    return []
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_inventory.py -v
```

Expected: all 12 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add inventory.py tests/test_inventory.py
git commit -m "feat: add inventory module with load_lineage and gate check functions"
```

---

## Task 4: Inventory update — `update_inventory`

**Files:**
- Modify: `inventory.py`
- Modify: `tests/test_inventory.py`

- [ ] **Step 1: Add tests for `update_inventory` to `tests/test_inventory.py`**

Append to `tests/test_inventory.py`:

```python
import csv as csv_mod
from unittest.mock import MagicMock
from inventory import update_inventory
from writer import CLASSIFICATION_FIELDS, LINEAGE_FIELDS


def _make_dev_rows():
    return [
        {
            "field_type": "ColumnField", "schema": "dbo", "table": "orders",
            "server_url": "http://dev", "site_id": "", "site_name": "DEV",
            "workbook_id": "dev1", "workbook_url": "http://dev/wb/dev1",
            "workbook": "Sales", "project": "Finance",
            "sheet": "Overview", "datasource": "DS1",
            "db_type": "sqlserver", "server": "db-dev", "port": "1433",
            "field_name": "amount", "field_description": "",
            "field_formula": "", "field_role": "Measure",
        },
        {
            "field_type": "CalculatedField", "schema": "", "table": "",
            "server_url": "http://dev", "site_id": "", "site_name": "DEV",
            "workbook_id": "dev1", "workbook_url": "http://dev/wb/dev1",
            "workbook": "Sales", "project": "Finance",
            "sheet": "Overview", "datasource": "DS1",
            "db_type": "", "server": "", "port": "",
            "field_name": "calc_field", "field_description": "",
            "field_formula": "SUM([amount])", "field_role": "Measure",
        },
    ]


_CLASSIFICATION = {
    "business_summary": "Sales overview",
    "pii": "No", "pii_reason": "",
    "regulatory": "No", "regulatory_label": "", "regulatory_risk": "Low", "regulatory_reason": "",
}


def test_update_inventory_appends_lineage_rows(tmp_path):
    # Pre-create lineage.csv with a header only
    lineage_path = tmp_path / "lineage.csv"
    with open(lineage_path, "w", newline="") as f:
        csv_mod.DictWriter(f, fieldnames=LINEAGE_FIELDS).writeheader()

    mock_wb = MagicMock()
    mock_wb.name = "Sales"
    mock_wb.project_name = "Finance"

    mock_deployed = MagicMock()
    mock_deployed.id = "prod99"

    update_inventory(
        _make_dev_rows(), _CLASSIFICATION, mock_wb, mock_deployed,
        str(tmp_path), "http://prod", "", "PROD",
    )

    with open(lineage_path, newline="") as f:
        rows = list(csv_mod.DictReader(f))

    # Only ColumnField rows with a table should be appended (1 of 2 dev_rows)
    assert len(rows) == 1
    assert rows[0]["server_url"] == "http://prod"
    assert rows[0]["site_id"] == ""
    assert rows[0]["site_name"] == "PROD"
    assert rows[0]["workbook_id"] == "prod99"
    assert rows[0]["workbook_url"] == "http://prod/#/workbooks/prod99"
    assert rows[0]["table"] == "orders"


def test_update_inventory_appends_classification_row(tmp_path):
    # Pre-create both CSVs with headers
    lineage_path = tmp_path / "lineage.csv"
    class_path = tmp_path / "classification.csv"
    with open(lineage_path, "w", newline="") as f:
        csv_mod.DictWriter(f, fieldnames=LINEAGE_FIELDS).writeheader()
    with open(class_path, "w", newline="") as f:
        csv_mod.DictWriter(f, fieldnames=CLASSIFICATION_FIELDS).writeheader()

    mock_wb = MagicMock()
    mock_wb.name = "Sales"
    mock_wb.project_name = "Finance"

    mock_deployed = MagicMock()
    mock_deployed.id = "prod99"

    update_inventory(
        _make_dev_rows(), _CLASSIFICATION, mock_wb, mock_deployed,
        str(tmp_path), "http://prod", "", "PROD",
    )

    with open(class_path, newline="") as f:
        rows = list(csv_mod.DictReader(f))

    assert len(rows) == 1
    assert rows[0]["workbook_id"] == "prod99"
    assert rows[0]["workbook"] == "Sales"
    assert rows[0]["server_url"] == "http://prod"
    assert rows[0]["pii"] == "No"
```

- [ ] **Step 2: Run new tests to verify they fail**

```bash
uv run pytest tests/test_inventory.py::test_update_inventory_appends_lineage_rows tests/test_inventory.py::test_update_inventory_appends_classification_row -v
```

Expected: `ImportError` — `update_inventory` not defined yet.

- [ ] **Step 3: Add `update_inventory` and `_append_csv` to `inventory.py`**

Append to `inventory.py`:

```python
from writer import CLASSIFICATION_FIELDS, LINEAGE_FIELDS


def _workbook_url(server_url: str, site_id: str, workbook_id: str) -> str:
    if site_id:
        return f"{server_url}/#/site/{site_id}/workbooks/{workbook_id}"
    return f"{server_url}/#/workbooks/{workbook_id}"


def _append_csv(rows: list[dict], path: str, fields: list[str]) -> None:
    """Append rows to a CSV, writing header only if the file doesn't exist."""
    write_header = not os.path.exists(path)
    with open(path, "a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        if write_header:
            writer.writeheader()
        writer.writerows(rows)
    log.info("Appended %d rows to %s", len(rows), path)


def update_inventory(
    dev_rows: list[dict],
    classification: dict,
    workbook,
    deployed_wb,
    folder: str,
    prod_server_url: str,
    prod_site_id: str,
    prod_site_name: str,
) -> None:
    """Append newly deployed workbook rows to PROD lineage.csv and classification.csv.

    dev_rows: raw rows from fetch_workbook_lineage (all field types)
    workbook: TSC WorkbookItem from DEV (name, project_name)
    deployed_wb: TSC WorkbookItem from PROD publish (id)
    """
    prod_wb_url = _workbook_url(prod_server_url, prod_site_id, deployed_wb.id)

    prod_lineage_rows = [
        {
            **row,
            "server_url": prod_server_url,
            "site_id": prod_site_id,
            "site_name": prod_site_name,
            "workbook_id": deployed_wb.id,
            "workbook_url": prod_wb_url,
        }
        for row in dev_rows
        if row.get("field_type") == "ColumnField" and row.get("table")
    ]
    _append_csv(prod_lineage_rows, os.path.join(folder, "lineage.csv"), LINEAGE_FIELDS)

    prod_classification_row = {
        "server_url": prod_server_url,
        "site_id": prod_site_id,
        "site_name": prod_site_name,
        "workbook_id": deployed_wb.id,
        "workbook_url": prod_wb_url,
        "workbook": workbook.name,
        "project": workbook.project_name or "",
        **classification,
    }
    _append_csv([prod_classification_row], os.path.join(folder, "classification.csv"), CLASSIFICATION_FIELDS)
```

- [ ] **Step 4: Run all inventory tests**

```bash
uv run pytest tests/test_inventory.py -v
```

Expected: all 14 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add inventory.py tests/test_inventory.py
git commit -m "feat: add update_inventory to inventory module"
```

---

## Task 5: Deployer — `download_workbook` + `publish_workbook`

**Files:**
- Create: `deployer.py`
- Create: `tests/test_deployer.py`

- [ ] **Step 1: Write the failing tests**

Create `tests/test_deployer.py`:

```python
import pytest
from unittest.mock import MagicMock, patch
from deployer import download_workbook, publish_workbook


def test_download_workbook_returns_path():
    mock_server = MagicMock()
    mock_server.workbooks.download.return_value = "/tmp/Sales.twbx"

    path = download_workbook(mock_server, "wb123", "/tmp")

    assert path == "/tmp/Sales.twbx"
    mock_server.workbooks.download.assert_called_once_with(
        "wb123", filepath="/tmp", no_extract=False
    )


def test_publish_workbook_success():
    mock_project = MagicMock()
    mock_project.id = "proj1"
    mock_project.name = "Finance"

    mock_published_wb = MagicMock()
    mock_published_wb.id = "prod99"
    mock_published_wb.name = "Sales"

    mock_server = MagicMock()
    mock_server.workbooks.publish.return_value = mock_published_wb

    with patch("deployer.TSC.Pager", return_value=[mock_project]):
        result = publish_workbook(mock_server, "/tmp/Sales.twbx", "Finance")

    assert result.id == "prod99"
    mock_server.workbooks.publish.assert_called_once()
    call_args = mock_server.workbooks.publish.call_args
    assert call_args[0][1] == "/tmp/Sales.twbx"  # file path


def test_publish_workbook_project_not_found():
    mock_server = MagicMock()

    with patch("deployer.TSC.Pager", return_value=[]):
        with pytest.raises(ValueError, match="not found on PROD"):
            publish_workbook(mock_server, "/tmp/Sales.twbx", "NonExistent")
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_deployer.py -v
```

Expected: `ModuleNotFoundError: No module named 'deployer'`.

- [ ] **Step 3: Create `deployer.py`**

```python
import logging

import tableauserverclient as TSC

log = logging.getLogger(__name__)


def download_workbook(server: TSC.Server, workbook_id: str, tmp_dir: str) -> str:
    """Download workbook .twbx to tmp_dir and return the local file path."""
    path = server.workbooks.download(workbook_id, filepath=tmp_dir, no_extract=False)
    log.info("Downloaded workbook %s to %s", workbook_id, path)
    return path


def publish_workbook(server: TSC.Server, twbx_path: str, project_name: str) -> TSC.WorkbookItem:
    """Publish .twbx to PROD server under project_name, overwriting if already exists."""
    projects = list(TSC.Pager(server.projects))
    project = next((p for p in projects if p.name == project_name), None)
    if project is None:
        raise ValueError(f"Project {project_name!r} not found on PROD server")

    wb_item = TSC.WorkbookItem(project.id)
    published = server.workbooks.publish(wb_item, twbx_path, TSC.Server.PublishMode.Overwrite)
    log.info("Published workbook to PROD: %s (id: %s)", published.name, published.id)
    return published
```

- [ ] **Step 4: Run tests to verify they pass**

```bash
uv run pytest tests/test_deployer.py -v
```

Expected: all 3 tests PASS.

- [ ] **Step 5: Commit**

```bash
git add deployer.py tests/test_deployer.py
git commit -m "feat: add deployer module with TSC download and publish"
```

---

## Task 6: CLI entry point — `deploy_gate.py`

**Files:**
- Create: `deploy_gate.py`
- Create: `tests/test_deploy_gate.py`

- [ ] **Step 1: Write the failing tests for `parse_workbook_url`**

Create `tests/test_deploy_gate.py`:

```python
import pytest
from deploy_gate import parse_workbook_url


def test_parse_url_with_named_site():
    url = "https://tableau-dev.company.com/#/site/sales/workbooks/abc123"
    server_url, site_id, workbook_id = parse_workbook_url(url)
    assert server_url == "https://tableau-dev.company.com"
    assert site_id == "sales"
    assert workbook_id == "abc123"


def test_parse_url_default_site():
    url = "https://tableau.company.com/#/workbooks/xyz789"
    server_url, site_id, workbook_id = parse_workbook_url(url)
    assert server_url == "https://tableau.company.com"
    assert site_id == ""
    assert workbook_id == "xyz789"


def test_parse_url_invalid_raises():
    with pytest.raises(ValueError, match="Cannot parse workbook URL"):
        parse_workbook_url("https://example.com/dashboard")


def test_parse_url_preserves_scheme():
    url = "https://my-server.internal/#/site/dev/workbooks/deadbeef"
    server_url, site_id, workbook_id = parse_workbook_url(url)
    assert server_url == "https://my-server.internal"
    assert site_id == "dev"
    assert workbook_id == "deadbeef"
```

- [ ] **Step 2: Run tests to verify they fail**

```bash
uv run pytest tests/test_deploy_gate.py -v
```

Expected: `ModuleNotFoundError: No module named 'deploy_gate'`.

- [ ] **Step 3: Create `deploy_gate.py`**

```python
import json
import logging
import sys
import tempfile
from urllib.parse import urlparse

from classifier import classify_workbook
from config import find_deployment_target, find_env_by_server, load_config
from deployer import download_workbook, publish_workbook
from inventory import check_pii_regulatory, check_table_overlap, load_lineage, update_inventory
from tableau import authenticate, fetch_workbook_lineage, get_site_name, get_workbook_by_id
from writer import build_classifier_json, resolve_output_folder

log = logging.getLogger(__name__)


def parse_workbook_url(url: str) -> tuple[str, str, str]:
    """Parse server_url, site_id, workbook_id from a Tableau workbook URL.

    Handles:
      https://host/#/site/{site_id}/workbooks/{workbook_id}
      https://host/#/workbooks/{workbook_id}
    """
    parsed = urlparse(url)
    server_url = f"{parsed.scheme}://{parsed.netloc}"
    parts = [p for p in parsed.fragment.split("/") if p]

    if len(parts) >= 4 and parts[0] == "site" and parts[2] == "workbooks":
        return server_url, parts[1], parts[3]
    if len(parts) >= 2 and parts[0] == "workbooks":
        return server_url, "", parts[1]

    raise ValueError(f"Cannot parse workbook URL: {url!r}")


def _err(message: str) -> dict:
    return {"status": "error", "error": message}


def main() -> None:
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    if len(sys.argv) != 2:
        print(json.dumps(_err("Usage: deploy_gate.py <workbook_url>")))
        sys.exit(1)

    workbook_url = sys.argv[1]
    config = load_config("config.yaml")
    api_key = config["anthropic_key"]

    try:
        server_url, site_id, workbook_id = parse_workbook_url(workbook_url)
    except ValueError as e:
        print(json.dumps(_err(str(e))))
        sys.exit(1)

    try:
        source_creds = find_env_by_server(config, server_url, site_id)
        target_creds = find_deployment_target(config)
    except ValueError as e:
        print(json.dumps(_err(str(e))))
        sys.exit(1)

    try:
        dev_server = authenticate(
            source_creds["server"], source_creds["site_id"],
            source_creds["token_name"], source_creds["token_value"],
        )
        workbook = get_workbook_by_id(dev_server, workbook_id)
        site_name = get_site_name(dev_server)
        rows = fetch_workbook_lineage(dev_server, workbook, server_url, site_id, site_name)
    except Exception as e:
        print(json.dumps(_err(f"Failed to fetch lineage from DEV: {e}")))
        sys.exit(1)

    if not rows:
        print(json.dumps(_err(f"No lineage data found for workbook {workbook_id!r}. Cannot classify.")))
        sys.exit(1)

    try:
        classifier_json = build_classifier_json(rows)
        classification = classify_workbook(classifier_json, api_key)
    except Exception as e:
        print(json.dumps(_err(f"Classification failed: {e}")))
        sys.exit(1)

    prod_folder = resolve_output_folder(target_creds["env_name"], target_creds["site_id"])

    try:
        prod_lineage = load_lineage(prod_folder)
    except FileNotFoundError as e:
        print(json.dumps(_err(str(e))))
        sys.exit(1)

    rejections = check_pii_regulatory(classification) + check_table_overlap(
        rows, prod_lineage, target_creds["server"], target_creds["site_id"]
    )

    if rejections:
        print(json.dumps({
            "status": "rejected",
            "workbook_id": workbook_id,
            "workbook_name": workbook.name,
            "workbook_url": workbook_url,
            "rejections": rejections,
            "classification": classification,
        }, indent=2))
        sys.exit(1)

    try:
        with tempfile.TemporaryDirectory() as tmp_dir:
            twbx_path = download_workbook(dev_server, workbook_id, tmp_dir)
            prod_server = authenticate(
                target_creds["server"], target_creds["site_id"],
                target_creds["token_name"], target_creds["token_value"],
            )
            deployed_wb = publish_workbook(prod_server, twbx_path, workbook.project_name)
    except Exception as e:
        print(json.dumps(_err(f"Deployment failed: {e}")))
        sys.exit(1)

    prod_site_name = get_site_name(prod_server)
    update_inventory(
        rows, classification, workbook, deployed_wb,
        prod_folder, target_creds["server"], target_creds["site_id"], prod_site_name,
    )

    prod_wb_url = (
        f"{target_creds['server']}/#/site/{target_creds['site_id']}/workbooks/{deployed_wb.id}"
        if target_creds["site_id"]
        else f"{target_creds['server']}/#/workbooks/{deployed_wb.id}"
    )
    print(json.dumps({
        "status": "deployed",
        "workbook_id": deployed_wb.id,
        "workbook_name": workbook.name,
        "workbook_url": prod_wb_url,
        "classification": classification,
    }, indent=2))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run `parse_workbook_url` tests**

```bash
uv run pytest tests/test_deploy_gate.py -v
```

Expected: all 4 tests PASS.

- [ ] **Step 5: Run all tests to confirm nothing broken**

```bash
uv run pytest tests/ -v --ignore=tests/test_tableau_integration.py
```

Expected: all unit tests PASS.

- [ ] **Step 6: Commit**

```bash
git add deploy_gate.py tests/test_deploy_gate.py
git commit -m "feat: add deploy_gate CLI entry point"
```

---

## Task 7: Config example + CLAUDE.md update

**Files:**
- Modify: `config.example.yaml`
- Modify: `CLAUDE.md`

- [ ] **Step 1: Add deployment block to `config.example.yaml`**

Open `config.example.yaml` and append after the existing `environments:` block:

```yaml
deployment:
  target_env: prod       # must match an environment name above
  target_site_id: ""     # empty string = default site
```

- [ ] **Step 2: Update CLAUDE.md — add deployment gate to Project Structure and Commands**

In `CLAUDE.md`, add `deploy_gate.py`, `deployer.py`, `inventory.py` to the Project Structure section, and add this to the Commands section:

```
uv run python deploy_gate.py "<workbook_url>"   # deploy workbook from DEV to PROD with gate checks
```

Also add rows to the Implementation Status table:

```
| 13. Deployment gate | **DONE** | deploy_gate.py: PII/regulatory/overlap checks + TSC download/publish + inventory update |
```

- [ ] **Step 3: Run the full test suite one final time**

```bash
uv run pytest tests/ -v --ignore=tests/test_tableau_integration.py
```

Expected: all tests PASS.

- [ ] **Step 4: Commit**

```bash
git add config.example.yaml CLAUDE.md
git commit -m "docs: update config.example.yaml and CLAUDE.md for deployment gate"
```

---

## Self-Review

**Spec coverage:**

| Spec requirement | Task |
|---|---|
| `parse_workbook_url()` → server_url, site_id, workbook_id | Task 6 |
| `find_env_by_server()` from config | Task 1 |
| `find_deployment_target()` from config | Task 1 |
| `get_workbook_by_id()` in tableau | Task 2 |
| `load_lineage()` | Task 3 |
| `check_pii_regulatory()` — all checks run regardless | Task 3 |
| `check_table_overlap()` — (schema, table) exact set, exclude server host | Task 3 |
| `update_inventory()` — append with PROD coordinates | Task 4 |
| `download_workbook()` via TSC | Task 5 |
| `publish_workbook()` via TSC Overwrite mode | Task 5 |
| JSON stdout — rejected shape with conflicting_workbooks.name+url | Task 6 |
| JSON stdout — deployed shape with PROD URL | Task 6 |
| Exit code 0 = deployed, 1 = rejected/error | Task 6 |
| Error: URL not matched in config → JSON error | Task 6 |
| Error: workbook not found on DEV → JSON error | Task 6 |
| Error: Claude fails → JSON error, no deploy | Task 6 |
| Error: PROD inventory missing → JSON error with hint | Task 3 |
| Error: TSC publish fails → JSON error, inventory not updated | Task 6 |
| `deployment:` block in config.example.yaml | Task 7 |

All requirements covered.
