# OptionEdge_AI v11.28.56 — Unified Time / Clock Truth Phase

## Purpose
This phase adds a single exchange-aware time authority so decisions, candles, quotes, orders, alerts, dashboard, Excel/report and audit rows preserve one normalized clock contract.

## Implemented
- Added `optionedge_ai/unified_truth/unified_time_truth.py`.
- Added `UnifiedTimeAuthority` and `UnifiedTimeSnapshot`.
- Added `TIME_CLOCK_TRUTH` as a first-class unified truth layer.
- `LogRouter` now stamps every shared log row with:
  - `time_authority`
  - `unified_timestamp_utc`
  - `unified_timestamp_local`
  - `unified_epoch_ms`
  - `exchange_timezone`
  - `business_date`
  - `market_session_state`
  - `clock_drift_ms`
  - `event_age_ms`
  - `clock_drift_status`
  - `freshness_status`
  - `normalized_event_timestamp_utc`
  - `normalized_event_timestamp_local`
- CSV log file partitioning now uses the same `UnifiedTimeAuthority` business date instead of a private local `datetime.now()` date.
- `UnifiedTruthHub` now publishes `unified_time_clock_truth` rows.
- `UnifiedTruthCentralReadMode` can centrally read `TIME_CLOCK_TRUTH`.
- `UnifiedTruthHardEnforcer` checks `TIME_CLOCK_TRUTH` as a required pre-order truth layer.
- Dashboard Unified Truth Hub now shows **Unified Time / Clock Truth**.
- Excel export now includes **Unified Time Clock** sheet.

## Safety / Flow
- Existing PAPER/LIVE flow is preserved.
- Existing risk, broker, kill-switch, data-truth, governance and legacy fallback gates are not bypassed.
- No fake/dummy market data added.
- Config file unchanged.
- `.vscode/launch.json` preserved.

## Validation
- Python compile passed.
- Targeted unified-time tests passed.
- Full regression passed: 208 passed, 1 warning.
