# Tableau Lineage Extractor

Extracts full data lineage for all published Tableau workbooks across multiple environments and sites via the Tableau Metadata API (GraphQL). Uses Claude AI to generate business summaries and PII/regulatory classification.

## Output

```
<env>/<site>/
  lineage.csv          — one row per workbook + sheet + upstream table + field
  classification.csv   — one row per workbook (AI-generated)
  workbooks/           — per-workbook JSON used as Claude input and audit trail
```

## Setup

Copy `config.example.yaml` to `config.yaml` and fill in Tableau server credentials and Anthropic API key.

## Run

```bash
uv run python extract_lineage.py        # full pipeline (all active environments)
uv run pytest tests/ -v                 # unit tests
uv run pytest tests/test_tableau_integration.py -v  # requires live config.yaml
```

## Prompt

The Claude system prompt is in `prompts/classifier_system.txt` — edit it directly to tune classification behaviour without touching code.
