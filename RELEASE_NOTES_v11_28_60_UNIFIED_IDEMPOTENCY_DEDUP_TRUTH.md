# OptionEdge_AI v11.28.60 — Unified Deduplication / Idempotency Truth

## Purpose
This patch adds an institution-grade Unified Deduplication / Idempotency Truth layer so repeated signal/order/alert/report events cannot silently become duplicate execution intent.

## Implemented
- Added `IDEMPOTENCY_DEDUP_TRUTH` as a first-class Unified Truth layer.
- Added central `UnifiedIdempotencyDedupAuthority`.
- Added deterministic `idempotency_key` generation for reusable records.
- Added persistent central dedupe ledger at `data/state/unified_idempotency_ledger.json`.
- Added duplicate protection contracts:
  - duplicate signal publish guard
  - duplicate order/execution intent guard
  - duplicate alert/report visibility guard
  - order submission lock contract
  - same-symbol / same-strategy duplicate guard
- `LogRouter` now stamps shared rows with:
  - `idempotency_key`
  - `idempotency_scope`
  - `dedupe_status`
  - `dedupe_action`
  - `dedupe_score`
  - `duplicate_count`
- Duplicate order/execution rows are marked `DUPLICATE_INTENT_BLOCK_REQUIRED` / `BLOCK_EXECUTION_DUPLICATE`.
- Dashboard Unified Truth Hub now includes:
  - Unified Deduplication / Idempotency Truth
  - Idempotency / Duplicate Violations
- Excel export now includes:
  - Unified Idempotency Dedup
  - Unified Duplicate Violations
- Central Publish, Central Read and Hard Enforcement include `IDEMPOTENCY_DEDUP_TRUTH`.

## Safety
- Existing PAPER/LIVE flow preserved.
- Existing dashboard global CSS/look-and-feel untouched.
- Existing risk/data-truth/broker/governance/kill-switch gates not bypassed.
- No fake/dummy data added.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Validation
- Python compile passed.
- Full regression passed: 218 passed, 1 warning.
- New unified idempotency tests passed.
