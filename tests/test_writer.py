import csv
import os
import pytest
from writer import resolve_output_folder, LINEAGE_FIELDS, CLASSIFICATION_FIELDS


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


def test_resolve_output_folder_default_site(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = resolve_output_folder("prod", "")
    assert folder == os.path.join("prod", "default")


def test_resolve_output_folder_named_site(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = resolve_output_folder("prod", "sales")
    assert folder == os.path.join("prod", "sales")


def test_resolve_output_folder_creates_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = resolve_output_folder("prod", "mysite")
    assert os.path.isdir(folder)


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
    rows = _sample_rows() + [_sample_rows()[0]]
    result = build_classifier_json(rows)
    assert list(result["fields"].keys()).count("Customer NI Number") == 1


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
