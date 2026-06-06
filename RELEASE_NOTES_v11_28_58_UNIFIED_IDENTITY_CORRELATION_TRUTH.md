# OptionEdge_AI v11.28.58 — Unified Identity / Correlation Truth

## Objective

This patch implements the Unified Identity / Correlation Truth phase on top of v11.28.57.

The goal is to ensure every reusable event can be traced across:

- scan
- signal
- decision
- trade
- order
- broker order
- position
- alert / Telegram / popup
- report / Excel
- audit / replay

under one central `truth_id` and `correlation_id` contract.

## What changed

### New module

- `optionedge_ai/unified_truth/unified_identity_truth.py`

### New first-class truth layer

- `IDENTITY_CORRELATION_TRUTH`

### New central fields stamped on shared rows

- `truth_id`
- `correlation_id`
- `scan_id`
- `decision_id`
- `signal_id`
- `trade_id`
- `order_id`
- `broker_order_id`
- `position_id`
- `alert_id`
- `report_id`
- `snapshot_id`
- `market_snapshot_id`
- `option_chain_snapshot_id`
- `execution_id`
- `risk_approval_id`
- `identity_status`
- `identity_score`
- `identity_chain`
- `identity_fields_present`
- `identity_fields_missing`

### New log categories

- `unified_identity_correlation_truth`
- `unified_identity_correlation_status`
- `unified_identity_correlation_violations`
- `unified_published_identity_correlation_truth`

### Dashboard

Unified Truth Hub now includes:

- Unified Identity / Correlation Truth
- Identity / Correlation Violations

### Excel export

New sheets:

- Unified Identity Correlation
- Unified Identity Violations

### Enforcement and read mode

- Central Read Mode includes `IDENTITY_CORRELATION_TRUTH`.
- Hard Enforcement Mode requires `IDENTITY_CORRELATION_TRUTH` before PAPER/LIVE pre-order approval.
- Orphan alerts/orders/reports are visible as identity violations instead of silently breaking replay/audit traceability.

## Safety

- No broker call changes.
- No execution routing changes.
- No fake or dummy data added.
- Existing PAPER/LIVE flow preserved.
- Existing dashboard global CSS/look-and-feel untouched.
- `config/app_config.yaml` unchanged.
- `.vscode/launch.json` preserved.

## Validation performed

- Python compile check passed.
- Unified identity smoke test passed.
- Regression subset passed.
- Full regression passed: 212 passed, 1 warning.
