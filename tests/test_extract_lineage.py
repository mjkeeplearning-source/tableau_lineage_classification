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
