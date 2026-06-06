# OptionEdge_AI v11.28.82 - Async Decision Log Writer + Participant OI Recovery

Base: `v11_28_81_clean_runtime_zero_data`

## Root problem addressed
Fresh runtime logs showed Kite/index/option-chain quote stages completing quickly while each symbol breached the scan SLA at `DECISION_PIPELINE_RUN_ONCE` / `DECISION_SUMMARY_LOGGING`. The root bottleneck was not Kite quote latency; it was hot-path persistence and shared CSV/DB/dashboard/unified-truth logging from parallel symbol threads.

## What changed

### 1. Single-writer async log queue for non-critical hot-path records
- Added LogRouter hot-path async mode.
- Normal decision/dashboard/analysis categories are enqueued and written by one background writer.
- Parallel NIFTY/BANKNIFTY scan threads no longer directly compete for the same decision-summary/dashboard CSV files.
- Queue metrics are available through `LogRouter.metrics()`.

### 2. Critical execution/risk-control writes remain synchronous
Force-sync categories include execution/order/broker/capital/kill-switch/manual-control/protection/state recovery categories. These are intentionally not queued because they can affect safety or audit of real order flow.

### 3. CSV writer hot-path optimization
- CsvStore now caches per-file headers.
- Existing common path no longer reads the whole CSV on every append.
- Full file rewrite happens only when a genuinely new column appears.

### 4. Unified truth post-decision persistence no longer blocks normal scan
`unified_data_truth` rows for `POST_DECISION` and `POST_DECISION_DATA_UNSAFE_FAST_FAIL` are eligible for async persistence. Pre-order / execution-critical truth remains synchronous.

### 5. Participant OI archive recovery
- Increased default participant OI lookback to 10 days.
- Tries NSE `nsearchives` and `archives` domains.
- Skips weekends to avoid predictable archive 404s.
- Error status now reports attempted archive candidates and clearly marks participant OI as optional context, not a trading-scan blocker.

## Validation
- `python -m compileall -q optionedge_ai` passed.
- `pytest -q tests/test_patch82_async_logging_and_participant_oi.py` passed: 4 tests.
- `python -m optionedge_ai.main --config config/app_config.yaml --refresh-instruments` with blank shared credentials returns the expected safe `BLOCKED_MISSING_KITE_CREDENTIALS` message without full app boot.

## Expected runtime result
- `DECISION_SUMMARY_LOGGING` should no longer consume 8-15 seconds in the symbol scan thread.
- Kite/option-chain quote timing should remain visible.
- If a scan still breaches SLA, the next active stage should identify a real decision-engine bottleneck instead of persistence contention.
