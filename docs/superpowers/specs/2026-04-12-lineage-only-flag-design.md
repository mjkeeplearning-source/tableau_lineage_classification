# Lineage-Only Flag Design

**Date:** 2026-04-12

## Goal

Allow individual environments to skip the Claude AI classification phase and only produce `lineage.csv`. Useful for environments where classification is not needed or where the Anthropic API key is not available.

## Config Schema

`lineage_only` is an optional boolean on each environment entry. Defaults to `false` (full pipeline runs). When `true`, Phase 2 (classification) is skipped entirely for all sites in that environment.

```yaml
environments:
  - name: prod
    lineage_only: false   # or omit — full pipeline
    server: https://tableau.company.com
    sites: [...]

  - name: dev
    lineage_only: true    # skips classification
    server: https://tableau-dev.company.com
    sites: [...]
```

## Changes

### `config.py` — `active_sites()`

Pass `lineage_only` through to the site dict:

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

### `extract_lineage.py` — `run_site()`

After writing `lineage.csv`, return early if `lineage_only` is set:

```python
write_csv(all_lineage_rows, os.path.join(output_folder, "lineage.csv"), LINEAGE_FIELDS)

if site["lineage_only"]:
    log.info("lineage_only=true — skipping classification")
    return

# Phase 2 — classification continues as before
```

## What Does Not Change

- `classifier.py` — no changes
- `writer.py` — no changes
- `tableau.py` — no changes
- `anthropic_key` — not required in `config.yaml` when all active environments have `lineage_only: true`

## Outputs When `lineage_only: true`

- `lineage.csv` — produced as normal
- `classification.csv` — not produced
- `workbooks/*.json` — not produced (classifier JSON is only built as input to Claude)
