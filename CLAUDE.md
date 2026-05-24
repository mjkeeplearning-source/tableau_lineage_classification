# Tableau Lineage Extractor

## What This Project Does

Extracts full data lineage for all published Tableau workbooks across multiple environments and sites via the Tableau Metadata API (GraphQL). Outputs two CSVs per site and uses Claude AI to generate business summaries and PII/regulatory classification.

## Key Documents

| Document | Purpose |
|---|---|
| `docs/superpowers/specs/2026-04-11-tableau-lineage-design.md` | Full design spec — what we're building and why |
| `docs/superpowers/plans/2026-04-11-tableau-lineage.md` | Original implementation plan (Tasks 1–8) |
| `docs/superpowers/plans/2026-04-11-clean-lineage-classifier-json.md` | Plan: clean lineage + per-workbook classifier JSON (complete) |

## Project Structure

```
extract_lineage.py   ← CLI entry point (config-driven, reads config.yaml)
deploy_gate.py       ← Deployment gate CLI (DEV→PROD with PII/overlap checks) [planned]
tableau.py           ← Tableau auth + GraphQL lineage query
classifier.py        ← Claude API: formula extraction + classification
writer.py            ← CSV writing + output folder resolution
config.py            ← Config loading + env/site resolution
inventory.py         ← PROD inventory load, gate checks, update [planned]
deployer.py          ← TSC workbook download + publish [planned]
prompts/
  classifier_system.txt  ← Claude system prompt (edit here to tune classification behaviour)
tests/
  test_writer.py
  test_classifier.py
  test_config_deploy.py  ← [planned]
  test_tableau_deploy.py ← [planned]
  test_inventory.py      ← [planned]
  test_deployer.py       ← [planned]
  test_deploy_gate.py    ← [planned]
docs/
  superpowers/
    specs/           ← design specs
    plans/           ← implementation plans
```

## Output Structure

```
<env>/
  <site>/                    ← "default" when site_id is empty string
    lineage.csv              ← one row per workbook + sheet + table + field (ColumnFields only)
    classification.csv       ← one row per workbook (AI-generated)
    workbooks/
      <Name>_<last4>.json    ← per-workbook classifier input (all fields + extracted semantics)
```

## Key Design Decisions

- **Tableau Metadata API only** — no local .twb/.twbx file parsing
- **Sheet-level traversal** — only fields actually used in reports (not all datasource fields)
- **Config-file driven** — `config.yaml` at project root; `active_environments` list controls which envs run
- **Halt per site** on failure — logged to `failures.csv`, continues with other sites
- **Claude `claude-sonnet-4-6`** — UK bank context: GDPR, FCA, PRA, Basel III, BCBS, FATCA, MiFID II, IFRS 9
- **Calculated field formulas** — semantically extracted (references, outputs, thresholds, patterns) not sent raw
- **Claude system prompt** — lives in `prompts/classifier_system.txt`; loaded at runtime so it can be edited without touching code. User prompt (fields split into Dimensions / Measures / Calculated Fields sections) is built dynamically in `build_prompt()`
- **Clean lineage** — `lineage.csv` contains only `ColumnField` rows with a real upstream table; calculated/group/bin fields excluded
- **Per-workbook classifier JSON** — `workbooks/<Name>_<last4>.json` saved per workbook with all fields + pre-extracted semantics; used as Claude input and audit trail

## Implementation Status

| Task | Status | Description |
|---|---|---|
| 1. Project setup | **DONE** | pyproject.toml, dependencies, empty module files |
| 2. Writer module | **DONE** | writer.py + tests |
| 3. Tableau auth + workbook fetch | **DONE** | tableau.py (auth, site, workbook list) + integration tests |
| 3a. Config file + output structure | **DONE** | config.yaml, config.py, writer outputs to env/site/ |
| 4. Lineage GraphQL query | **DONE** | tableau.py (sheet → fields → tables) — tested against all 3 workbooks on real Tableau Server |
| 5. Claude classifier | **DONE** | classifier.py + 17 unit tests + integration tested against all 3 real workbooks via Claude API |
| 6. CLI entry point | **DONE** | extract_lineage.py — config-driven, iterates all active environments/sites |
| 7. Run all tests | **DONE** | all pass |
| 8. Smoke test | **DONE** | end-to-end run completed — real Tableau + Claude API |
| 9. Logging to file | **DONE** | `config.yaml` has a `logging` section; logs written to console + file; DEBUG logs full LLM prompt/response per workbook |
| 10. Clean lineage + per-workbook JSON | **DONE** | filter_lineage_rows (ColumnField only), build_classifier_json, write_json, workbook_json_path; classify_workbook now accepts JSON dict; 37 unit tests + 19 integration tests; e2e: 256 lineage rows + 4 JSON files + 4 classification rows |
| 11. Prompt externalised | **DONE** | `_SYSTEM_PROMPT` moved to `prompts/classifier_system.txt`; loaded at runtime — edit prompt without touching code |
| 12. Token cost optimisation | **DONE** | `build_prompt()` drops `Database types` entirely; strips Tableau extract artefacts (`Extract`, `hyper`) from `Schemas`/`Tables` before sending to Claude — raw JSON audit trail unchanged |

To re-run against Tableau Server, ensure `config.yaml` has valid credentials and run `uv run python extract_lineage.py`.

## Implementation Tracking

| Plan | Title | Status | File |
|------|-------|--------|------|
| 1 | Deployment Gate Implementation Plan | 🔄 ACTIVE | `docs/superpowers/plans/2026-05-24-deployment-gate.md` |

## Commands

```bash
uv run python extract_lineage.py        # reads config.yaml at project root
uv run pytest tests/ -v                 # unit tests (writer, classifier)
uv run pytest tests/test_tableau_integration.py -v  # requires real config.yaml
```
