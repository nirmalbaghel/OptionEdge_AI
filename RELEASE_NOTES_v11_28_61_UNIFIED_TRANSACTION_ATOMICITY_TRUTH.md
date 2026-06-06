# OptionEdge_AI v11.28.61 — Unified Transaction / Atomicity Truth

## Purpose
This patch adds the next Unified Truth Reliability Hardening phase: **Unified Transaction / Atomicity Truth**.

The goal is to prevent inconsistent trading side effects such as:

- decision approved but pre-order audit missing
- order sent but broker response/audit missing
- broker response captured but post-order audit missing
- dashboard/report updated from an incomplete transaction
- partial/interrupted order flow continuing silently

## Institution-grade transaction contract
Every side-effecting trade transaction is now traced under one `transaction_id` and expected to progress through this sequence:

1. `DECISION_SNAPSHOT_FROZEN`
2. `RISK_APPROVED`
3. `EXECUTION_INTENT_CREATED`
4. `PRE_ORDER_AUDIT_WRITTEN`
5. `ORDER_SENT`
6. `BROKER_RESPONSE_CAPTURED`
7. `POST_ORDER_AUDIT_WRITTEN`
8. `DASHBOARD_REPORT_UPDATED`

If a later phase appears before required earlier phases, or a phase fails, the system marks it as:

- `PARTIAL_TRANSACTION`
- `RECOVERY_REQUIRED`

These states are execution-blocking under hard enforcement.

## Added

- New module:
  - `optionedge_ai/unified_truth/unified_transaction_truth.py`
- New first-class truth layer:
  - `TRANSACTION_ATOMICITY_TRUTH`
- New persisted categories:
  - `unified_transaction_atomicity_truth`
  - `unified_transaction_atomicity_status`
  - `unified_transaction_atomicity_violations`
  - `unified_published_transaction_atomicity_truth`
- New persistent ledger:
  - `data/state/unified_transaction_ledger.json`
- New dashboard sections inside **System, Safety & Reports → Unified Truth Hub**:
  - Unified Transaction / Atomicity Truth
  - Transaction / Atomicity Violations
- New Excel sheets:
  - Unified Transaction Atomicity
  - Unified Transaction Violations
- New regression tests:
  - `tests/test_v11_28_61_unified_transaction_atomicity_truth.py`

## Integration

- `LogRouter` stamps every reusable shared row with transaction/atomicity fields.
- `UnifiedTruthHub` publishes `TRANSACTION_ATOMICITY_TRUTH` under the same `truth_id` contract.
- Central Publish Mode mirrors transaction truth.
- Central Read Mode can surface the transaction layer.
- Hard Enforcement Mode now requires `TRANSACTION_ATOMICITY_TRUTH` before PAPER/LIVE pre-order approval.

## Safety policy

- No fake/dummy data added.
- No global dashboard CSS changed.
- Existing PAPER/LIVE flow preserved.
- Existing risk, broker truth, data truth, governance, kill-switch and human override gates remain final.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Validation

- Python compile passed.
- Full regression passed: **222 passed, 1 warning**.
