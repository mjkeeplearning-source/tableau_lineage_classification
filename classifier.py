import json
import logging
import re
from pathlib import Path

from anthropic import Anthropic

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

_PROMPT_FILE = Path(__file__).parent / "prompts" / "classifier_system.txt"
_SYSTEM_PROMPT = _PROMPT_FILE.read_text(encoding="utf-8").strip()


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


def _field_line(name: str, desc: str) -> str:
    return f"  - {name} — {desc}" if desc else f"  - {name}"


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

    _extract_noise = {"extract", "hyper"}
    real_tables  = [t for t in tables  if t.lower() not in _extract_noise]
    real_schemas = [s for s in schemas if s.lower() not in _extract_noise]

    sections = (
        f"Workbook: {workbook_json['workbook']}\n"
        f"Project: {workbook_json['project']}\n"
        f"Sheets: {', '.join(sheets)}\n"
    )
    if real_schemas:
        sections += f"Schemas: {', '.join(real_schemas)}\n"
    if real_tables:
        sections += f"Tables: {', '.join(real_tables)}\n"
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
    match = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if match:
        text = match.group(1).strip()
    try:
        data = json.loads(text)
        return {k: data.get(k, "") for k in _EMPTY_CLASSIFICATION}
    except json.JSONDecodeError:
        log.warning("Could not parse Claude response as JSON: %s", raw[:200])
        return dict(_EMPTY_CLASSIFICATION)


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
