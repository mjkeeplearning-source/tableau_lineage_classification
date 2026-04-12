"""
Integration tests for Tableau auth and workbook fetch.
Requires a valid config.yaml at the project root with at least one active environment.
Tests are skipped if config.yaml is not found.
"""
import os
import pytest

CONFIG_PATH = os.path.join(os.path.dirname(__file__), "..", "config.yaml")


def _load_first_site():
    """Return the first active site config, or None if config.yaml missing."""
    if not os.path.exists(CONFIG_PATH):
        return None
    from config import load_config, active_sites
    config = load_config(CONFIG_PATH)
    sites = active_sites(config)
    return (sites[0], config["anthropic_key"]) if sites else None


@pytest.fixture(scope="module")
def site_config():
    result = _load_first_site()
    if result is None:
        pytest.skip("config.yaml not found or no active environments")
    return result


@pytest.fixture(scope="module")
def authenticated_server(site_config):
    from tableau import authenticate
    site, _ = site_config
    return authenticate(site["server"], site["site_id"], site["token_name"], site["token_value"])


def test_authenticate_returns_server(authenticated_server):
    import tableauserverclient as TSC
    assert isinstance(authenticated_server, TSC.Server)


def test_get_site_name_returns_string(authenticated_server):
    from tableau import get_site_name
    name = get_site_name(authenticated_server)
    assert isinstance(name, str)
    assert len(name) > 0


def test_fetch_all_workbooks_returns_list(authenticated_server):
    from tableau import fetch_all_workbooks
    workbooks = fetch_all_workbooks(authenticated_server)
    assert isinstance(workbooks, list)


def test_fetch_all_workbooks_have_expected_attributes(authenticated_server):
    from tableau import fetch_all_workbooks
    workbooks = fetch_all_workbooks(authenticated_server)
    if not workbooks:
        pytest.skip("No workbooks on this site")
    wb = workbooks[0]
    assert hasattr(wb, "id")
    assert hasattr(wb, "name")
    assert hasattr(wb, "project_name")


@pytest.fixture(scope="module")
def all_workbooks(authenticated_server):
    from tableau import fetch_all_workbooks
    workbooks = fetch_all_workbooks(authenticated_server)
    if not workbooks:
        pytest.skip("No workbooks on this site")
    return workbooks


@pytest.fixture(scope="module")
def all_lineage(authenticated_server, all_workbooks, site_config):
    from tableau import fetch_workbook_lineage
    site, _ = site_config
    return {
        wb.name: fetch_workbook_lineage(
            authenticated_server,
            wb,
            site["server"],
            site["site_id"],
            site["site_id"] or "default",
        )
        for wb in all_workbooks
    }


def test_lineage_fetched_for_all_workbooks(all_workbooks, all_lineage):
    assert set(all_lineage.keys()) == {wb.name for wb in all_workbooks}


def test_lineage_returns_list_for_each_workbook(all_lineage):
    for name, rows in all_lineage.items():
        assert isinstance(rows, list), f"{name}: expected list, got {type(rows)}"


def test_lineage_rows_have_required_keys(all_lineage):
    from writer import LINEAGE_FIELDS
    for name, rows in all_lineage.items():
        if not rows:
            continue
        for key in LINEAGE_FIELDS:
            assert key in rows[0], f"{name}: missing key '{key}'"


def test_lineage_workbook_name_populated(all_lineage):
    for name, rows in all_lineage.items():
        if not rows:
            continue
        assert rows[0]["workbook"] != "", f"{name}: workbook name empty"


def test_lineage_field_name_populated(all_lineage):
    for name, rows in all_lineage.items():
        if not rows:
            continue
        assert rows[0]["field_name"] != "", f"{name}: field_name empty"


def test_lineage_field_type_is_known(all_lineage):
    known_types = {"ColumnField", "CalculatedField", "GroupField", "BinField", "DatasourceField", ""}
    for name, rows in all_lineage.items():
        for row in rows:
            assert row["field_type"] in known_types, (
                f"{name}: unexpected field_type '{row['field_type']}'"
            )


def test_build_classifier_json_structure_on_real_lineage(all_lineage):
    from writer import build_classifier_json
    for name, rows in all_lineage.items():
        if not rows:
            continue
        result = build_classifier_json(rows)
        assert result["workbook"] == name, f"{name}: workbook name mismatch"
        assert isinstance(result["sheets"], list), f"{name}: sheets not a list"
        assert isinstance(result["fields"], dict), f"{name}: fields not a dict"
        assert len(result["fields"]) > 0, f"{name}: no fields in classifier JSON"


def test_build_classifier_json_calculated_fields_have_semantics(all_lineage):
    from writer import build_classifier_json
    for name, rows in all_lineage.items():
        if not rows:
            continue
        result = build_classifier_json(rows)
        for field_name, meta in result["fields"].items():
            if meta["type"] == "CalculatedField":
                # semantics may be None if formula was empty, but structure must be correct
                assert meta["semantics"] is None or isinstance(meta["semantics"], dict), (
                    f"{name}/{field_name}: semantics must be None or dict"
                )
                if meta["semantics"]:
                    assert "references" in meta["semantics"]
                    assert "outputs" in meta["semantics"]
                    assert "thresholds" in meta["semantics"]
                    assert "patterns" in meta["semantics"]


def test_build_classifier_json_column_fields_have_no_semantics(all_lineage):
    from writer import build_classifier_json
    for name, rows in all_lineage.items():
        if not rows:
            continue
        result = build_classifier_json(rows)
        for field_name, meta in result["fields"].items():
            if meta["type"] == "ColumnField":
                assert meta["semantics"] is None, (
                    f"{name}/{field_name}: ColumnField should have no semantics"
                )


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


def test_classification_returned_for_each_workbook(all_lineage, all_classifications):
    workbooks_with_rows = {name for name, rows in all_lineage.items() if rows}
    assert set(all_classifications.keys()) == workbooks_with_rows


def test_classification_has_required_keys(all_classifications):
    from writer import CLASSIFICATION_FIELDS
    non_base = [f for f in CLASSIFICATION_FIELDS if f not in (
        "server_url", "site_id", "site_name", "workbook_id", "workbook_url", "workbook", "project"
    )]
    for name, result in all_classifications.items():
        for key in non_base:
            assert key in result, f"{name}: missing key '{key}'"


def test_classification_pii_is_yes_or_no(all_classifications):
    for name, result in all_classifications.items():
        assert result["pii"] in ("Yes", "No"), f"{name}: unexpected pii value '{result['pii']}'"


def test_classification_regulatory_is_yes_or_no(all_classifications):
    for name, result in all_classifications.items():
        assert result["regulatory"] in ("Yes", "No"), (
            f"{name}: unexpected regulatory value '{result['regulatory']}'"
        )


def test_classification_regulatory_risk_is_valid(all_classifications):
    for name, result in all_classifications.items():
        if result["regulatory"] == "Yes":
            assert result["regulatory_risk"] in ("High", "Medium", "Low"), (
                f"{name}: unexpected regulatory_risk '{result['regulatory_risk']}'"
            )


def test_classification_business_summary_populated(all_classifications):
    for name, result in all_classifications.items():
        assert result["business_summary"] != "", f"{name}: business_summary is empty"
