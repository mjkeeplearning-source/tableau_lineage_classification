import json
import pytest
from classifier import build_prompt, parse_classification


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
