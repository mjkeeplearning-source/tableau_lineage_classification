# Tableau Workbook Lineage Extractor — Design Spec

**Date:** 2026-04-11

## Goal

Extract full data lineage and AI-generated business classification for all published Tableau workbooks from a Tableau Server or Tableau Cloud instance. Output two flat CSVs per site: `lineage.csv` (one row per field used in a sheet) and `classification.csv` (one row per workbook with business summary, PII and regulatory classification).

---

## Approach

**Tableau Metadata API** (`tableauserverclient`) for lineage + **Anthropic Claude API** for classification.

Reasons:
- Metadata API handles extracts, custom SQL, and sheet-level field traversal natively
- Sheet-level traversal (`sheet → upstreamFields`) ensures only fields rendered in reports are captured
- Claude generates business summaries and PII/regulatory classification from lineage context
- No local file access or XML hacking needed

---

## Input

CLI arguments:
- `--server` — Tableau Server URL (e.g., `https://tableau.company.com`)
- `--site` — Site ID (empty string `""` for default site)
- `--token-name` — Personal Access Token name
- `--token-value` — Personal Access Token value
- `--anthropic-key` — Anthropic API key

---

## Output

Output folder: `<site>/` (uses `default/` when site ID is empty string).

```
<site>/
  lineage.csv          ← one row per workbook + sheet + table + field
  classification.csv   ← one row per workbook (AI-generated)
```

---

## lineage.csv Columns

| Column | Source |
|---|---|
| `server_url` | CLI `--server` argument |
| `site_id` | CLI `--site` argument |
| `site_name` | Site display name from Tableau Server |
| `workbook_id` | Tableau workbook LUID |
| `workbook_url` | Direct URL to workbook on Tableau Server |
| `workbook` | Workbook name |
| `project` | Project/folder the workbook belongs to |
| `sheet` | Worksheet name where the field is used |
| `datasource` | Embedded datasource name |
| `db_type` | `connectionType` (e.g., `snowflake`, `postgres`, `sqlserver`) |
| `server` | `DatabaseServer.hostName` |
| `port` | `DatabaseServer.port` |
| `schema` | `DatabaseTable.schema` |
| `table` | `DatabaseTable.name` (or `CustomSQLTable` name) |
| `field_name` | Field display name (caption) as shown in the sheet |
| `field_description` | Field description from Tableau datasource (if populated) |
| `field_formula` | Calculated field formula (only populated for `CalculatedField` type) |
| `field_type` | `ColumnField`, `CalculatedField`, etc. |
| `field_role` | `Dimension` or `Measure` |

---

## classification.csv Columns

| Column | Source |
|---|---|
| `server_url` | CLI `--server` argument |
| `site_id` | CLI `--site` argument |
| `site_name` | Site display name from Tableau Server |
| `workbook_id` | Tableau workbook LUID |
| `workbook_url` | Direct URL to workbook on Tableau Server |
| `workbook` | Workbook name |
| `project` | Project/folder the workbook belongs to |
| `business_summary` | AI: purpose of the report + business data described |
| `pii` | AI: Yes / No |
| `pii_reason` | AI: reason for PII classification |
| `regulatory` | AI: Yes / No |
| `regulatory_label` | AI: GDPR, FCA, PRA, Basel III, BCBS, etc. |
| `regulatory_risk` | AI: High / Medium / Low |
| `regulatory_reason` | AI: reason for regulatory classification |

---

## Architecture

Single CLI script: `extract_lineage.py`

Two-phase pipeline:

```
Phase 1 — Lineage extraction
  authenticate(server, site, token_name, token_value)
  resolve_output_folder(site) → "<site>/"
  fetch_all_workbooks(server) → list of {id, name, project, luid, url, site_name}
    for each workbook:
      fetch_workbook_lineage(server, workbook) → list of lineage rows
        GraphQL: workbook → sheets → upstreamFields → upstreamTables → DB server
  write_csv(lineage_rows, "<site>/lineage.csv")

Phase 2 — AI classification
  for each unique workbook (from lineage rows):
    build_prompt(workbook_lineage_rows) → prompt string
    call_claude(prompt) → {business_summary, pii, pii_reason,
                            regulatory, regulatory_label,
                            regulatory_risk, regulatory_reason}
  write_csv(classification_rows, "<site>/classification.csv")
```

---

## GraphQL Query Pattern

Traverse via **sheets** to capture only fields used in reports:

```graphql
query WorkbookLineage($luid: String!) {
  workbooksConnection(filter: { luidWithin: [$luid] }) {
    nodes {
      name
      projectName
      sheetsConnection {
        nodes {
          name
          upstreamFields {
            name
            description
            __typename
            datasource { name }
            ... on ColumnField { role }
            ... on CalculatedField { role formula }
            upstreamTables {
              name
              schema
              connectionType
              database { connectionType }
              databaseServer { hostName port }
            }
          }
        }
      }
    }
  }
}
```

Paginate workbook list using `$first` / `$afterToken` + `pageInfo { hasNextPage endCursor }`.

---

## Claude Prompt Design

For each workbook, send Claude a structured prompt separating fields by role:

```
Workbook: Mortgage Risk Dashboard
Project: Credit Risk
Sheets: Portfolio Overview, Regional Breakdown
Database types: snowflake
Schemas: retail, risk
Tables: mortgage_applications, customer_profile

Dimensions (used for filtering/grouping — check these for PII):
  - Customer NI Number — National Insurance number of the applicant
  - Customer Date of Birth
  - Branch Code — Branch identifier

Measures (numerical values tracked — check these for regulatory metrics):
  - Approved Mortgage Amount — Total value approved for the applicant
  - LTV Ratio — Loan to value ratio at origination

Calculated Fields (derived logic — check formulas for business rules and risk):
  - Affordability Risk — Formula: IF [LTV Ratio] > 0.9 THEN 'High' ELSE 'Low' END
  - Monthly Stress Test — Formula: [Monthly Payment] / [Net Monthly Income]
```

**Why this structure:**
- Dimensions are the primary source of PII (identifiers, names, dates)
- Measures reveal financial/regulatory metrics
- Calculated field semantics expose business rules and risk computations Claude could not infer from names alone

## Calculated Field Formula Handling

Raw Tableau formulas (especially long CASE statements) are not sent to Claude directly. Instead, each formula is parsed by `extract_formula_semantics(formula)` to extract only the elements Claude needs for classification:

| Extracted element | Example | Why it matters |
|---|---|---|
| **Field references** | `[LTV Ratio]`, `[Customer NI Number]` | Reveals data dependencies — a calc field referencing `[Customer DOB]` is PII-adjacent |
| **Output values** | `High - Politically Exposed Person`, `Blocked` | String literals in THEN/ELSE reveal business categories and risk labels |
| **Numeric thresholds** | `> 0.9`, `< 50000` | Regulatory thresholds (LTV limits, capital ratios, income bands) |
| **LOD keywords** | `FIXED`, `INCLUDE`, `EXCLUDE` | Signals data scope changes — FIXED LODs often compute regulatory aggregates |
| **Pattern** | `CASE/WHEN`, `IF/THEN`, `LOD: FIXED` | High-level formula type |

**What Claude sees for a calculated field:**
```
Calculated Fields:
  - Affordability Risk — Risk band based on LTV | references: LTV Ratio, Monthly Payment
    | outputs: High, Medium, Low | thresholds: > 0.9 | pattern: IF/THEN
```

This is more token-efficient than raw formulas AND provides more signal — the output labels and referenced fields are the semantically meaningful parts for PII/regulatory classification.

Prompt instructs Claude to respond in structured JSON:

```json
{
  "business_summary": "...",
  "pii": "Yes",
  "pii_reason": "...",
  "regulatory": "Yes",
  "regulatory_label": "FCA",
  "regulatory_risk": "High",
  "regulatory_reason": "..."
}
```

Context provided to Claude: UK-based bank. Regulatory frameworks in scope: GDPR, FCA, PRA, Basel III, BCBS, FATCA, MiFID II, IFRS 9.

Use `claude-sonnet-4-6` model. Parse JSON response and emit as classification row.

---

## Libraries

| Library | Purpose |
|---|---|
| `tableauserverclient` | Auth + Metadata API GraphQL queries |
| `anthropic` | Claude API for business classification |
| `csv` | Stdlib — write output |
| `logging` | Stdlib — structured logging |

Install: `uv add tableauserverclient anthropic`

---

## Logging

- Level: INFO by default
- Log: authentication success/failure
- Log per workbook: `Processing workbook: <name> (project: <project>)`
- Log per sheet: `  Sheet: <name> — <N> fields used`
- Log: `Classifying workbook: <name>`
- Warn: sheets with no upstream fields
- Warn: fields with no upstream tables (pure calculated fields)
- Warn: Claude response not valid JSON — log raw response and skip classification row
- Error: per-workbook failures — log and continue, never crash

---

## Edge Cases

| Scenario | Handling |
|---|---|
| Extract-based datasource | Metadata API retains original DB info transparently |
| Custom SQL datasource | Exposed as `CustomSQLTable` — `table=<custom_sql_name>` |
| Calculated fields with no upstream table | Emit row with `table=''`, log warning |
| Field used in multiple sheets | One row per sheet — correctly duplicated |
| Workbook with no sheets | Log warning, skip |
| GraphQL query fails for a workbook | Log error, skip workbook, continue |
| Large site | Paginate workbook list with cursor-based pagination |
| Auth failure | Log error, exit immediately with clear message |
| Default site (empty string) | Output folder named `default/` |
| Claude returns invalid JSON | Log warning, write classification row with empty AI fields |

---

## CLI Usage

```bash
uv run extract_lineage.py \
  --server https://tableau.company.com \
  --site "" \
  --token-name my-token \
  --token-value xxxx-xxxx-xxxx \
  --anthropic-key sk-ant-xxxx

# Output: default/lineage.csv + default/classification.csv
```

---

## Testing

Manual smoke test against Tableau Server:
- Authenticate successfully
- Verify `<site>/lineage.csv` contains rows with all identifier columns populated
- Verify only fields visible in sheets appear — not all datasource fields
- Verify extract-based workbooks show correct original DB details (not `hyper`)
- Verify `<site>/classification.csv` has one row per workbook
- Verify PII/regulatory classifications look reasonable for a UK bank context
- Verify Claude JSON parse failures are logged and handled gracefully
