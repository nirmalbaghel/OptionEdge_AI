# OptionEdge_AI v11.28.57 — Unified Schema / Contract Version Truth

## Purpose
This patch implements the second reliability hardening layer after Unified Time / Clock Truth: a central, versioned schema contract so shared rows cannot drift across modules using different field names such as `oi_change_pct`, `oi_change_percent`, or `oi_change_percentage`.

## What changed
- Added `optionedge_ai/unified_truth/unified_schema_truth.py`.
- Added first-class truth layer: `SCHEMA_CONTRACT_TRUTH`.
- Added centralized schema alias canonicalization before central publish.
- `LogRouter` now validates/stamps shared rows with:
  - `schema_contract_version`
  - `canonical_schema_version`
  - `schema_contract_status`
  - `schema_contract_action`
  - `schema_contract_score`
  - `schema_contract_reason`
  - `schema_aliases_applied`
  - `schema_missing_required_fields`
  - `schema_deprecated_fields_seen`
- Added schema mirror categories:
  - `unified_schema_contract_truth`
  - `unified_schema_contract_status`
  - `unified_schema_contract_violations`
  - `unified_published_schema_contract_truth`
- Central Read Mode includes `SCHEMA_CONTRACT_TRUTH`.
- Hard Enforcement Mode requires `SCHEMA_CONTRACT_TRUTH` before pre-order approval.
- Unified Truth Hub now publishes a schema contract layer in decision truth rows.
- Dashboard Unified Truth Hub now shows Schema Contract Truth and Schema Contract Violations.
- Excel export now includes:
  - `Unified Schema Contract`
  - `Unified Schema Violations`

## Safety behavior
- No fake/dummy data added.
- Existing PAPER/LIVE flow preserved.
- Existing dashboard global CSS/look-and-feel untouched.
- Existing Options Intelligence isolated styling untouched.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.
- Schema validation is central and non-throwing at publish time, but missing required canonical fields are visible and eligible for hard enforcement block.

## Validation
- Python compile passed.
- New schema contract tests passed.
- Full regression passed: 212 passed, 1 warning.
