# OptionEdge_AI v11.28.43 - Decision Explainability, POP/EV Reliability & Trade Setup Watch

## Purpose
This patch moves the system beyond binary `TRADE / NO_TRADE` behaviour while preserving all existing PAPER and LIVE safety gates. The platform can now explain high-quality rejected setups as actionable watch states without weakening execution controls.

## Production changes
- Added strategy-agnostic `SpreadLegValidator` to block malformed multi-leg structures before POP/EV, PAPER execution, or LIVE execution.
- Blocks duplicate opposite same-contract legs such as BUY and SELL of the exact same tradingsymbol/strike/expiry/option type.
- Added `PopEvReliabilityAuditor` so `POP=0` is no longer blindly treated as a normal low-POP rejection when scenario/chain quality is suspicious.
- Added `TradeSetupWatchEngine` to convert repairable rejections into professional states:
  - `TRADE_SETUP_FORMING`
  - `TRADE_WATCH`
  - `WAIT_FOR_PRICE_IMPROVEMENT`
  - `WAIT_FOR_MTF_ALIGNMENT`
  - `WAIT_FOR_EV_POSITIVE`
  - `WAIT_FOR_POP_REPAIR`
- Improved rejection classification for:
  - `MARKET_PREDICTION_BLOCK`
  - `SCORE_BELOW_THRESHOLD`
  - `POP_ZERO_REQUIRES_DATA_AUDIT`
  - `SPREAD_LEG_VALIDATION_FAILED`
- Improved high score vs rejection explanation through candidate score breakdown fields.
- Data Truth Gate now shows a meaningful visibility row instead of a fully empty page when no candidate reached execution data validation.
- Broker Truth page now shows a safe visibility row when no mismatch/open-position reconciliation row exists.
- Exit Intelligence now clearly shows `NO_OPEN_POSITION` / `NO_EXIT_ACTION_REQUIRED` instead of confusing `HOLD_OR_WAIT` when there is no active position.
- Added new dashboard page: **Trade Setup Watch** under Decision & Risk grouping.
- Dashboard rows remain selected-symbol scoped.
- Existing `.vscode/launch.json` is preserved.

## Safety
- This patch does not make the system more aggressive by bypassing gates.
- PAPER and LIVE use the same structural leg validation, POP/EV audit, watch-state classification, and dashboard explanations.
- Watch-state rows are advisory only; they do not execute orders.

## Tests
- `python3 -m compileall -q optionedge_ai tests`
- `python3 -m pytest -q tests/test_v11_28_43_decision_explainability_watch.py`
- `python3 -m pytest -q tests/test_v11_28_42_position_reconciliation_repair.py tests/test_v11_28_43_decision_explainability_watch.py tests/test_v11_28_17_dashboard_symbol_scope.py tests/test_v11_28_21_professional_dashboard_normalization.py`
