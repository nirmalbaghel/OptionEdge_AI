# OptionEdge_AI v11.28.44 — Global Execution Siren Alerts

## Purpose
Adds a professional global siren-sound layer on top of the existing execution popup system without making alerts dependent on the selected dashboard symbol.

## What changed
- Added global execution siren controls to the dashboard.
- Added browser unlock flow: **Enable Sound Alerts**.
- Added loud siren only for execution and critical safety events:
  - `ORDER_EXECUTED`
  - `TRADE_ENTERED`
  - `TRADE_EXITED`
  - `SL_HIT`
  - `TARGET_HIT`
  - `LIVE_ORDER_REJECTED`
  - `BROKER_DESYNC_FATAL`
  - `KILL_SWITCH_TRIGGERED`
  - `PROTECTION_MISSING`
  - `POSITION_MISMATCH`
- Kept normal no-trade/watch/wait events silent:
  - `NO_TRADE`
  - `TRADE_WATCH`
  - `TRADE_SETUP_FORMING`
  - `WAIT_FOR_MTF_ALIGNMENT`
  - `WAIT_FOR_EV_POSITIVE`
  - `WAIT_FOR_POP_REPAIR`
  - `WAIT_FOR_PRICE_IMPROVEMENT`
- Added dashboard controls:
  - Alert Sound ON/OFF
  - Siren for LIVE Mode ON/OFF
  - Siren for PAPER Mode ON/OFF
  - Volume 0–100%
  - Repeat Until Acknowledged
  - Snooze
  - Test Siren
- Added config policy under `dashboard_server.execution_siren_alerts`.
- Added regression tests to prevent future selected-symbol filtering of execution-critical popups/siren alerts.

## Design rule
Execution-critical popup and siren alerts are global event-stream alerts. Selected symbol only filters dashboard pages/tables/charts; it must never suppress a trade/order/exit/risk siren from another configured symbol.

## Validation
- `python3 -m compileall -q optionedge_ai tests`
- `pytest -q tests/test_v11_28_44_execution_siren_alerts.py`
- `pytest -q tests/test_v11_28_43_decision_explainability_watch.py tests/test_v11_28_42_position_reconciliation_repair.py tests/test_v11_28_44_execution_siren_alerts.py tests/test_v11_28_17_dashboard_symbol_scope.py tests/test_v11_28_21_professional_dashboard_normalization.py`
