# Runtime Evidence Validation Report

Source: `/mnt/data/console_2026-06-02(2).log`
Parsed events: `35`
Overall status: **FAIL**

## Summary

- **cycles_seen**: `['1', '2']`
- **decision_stage_completed_count**: `0`
- **decision_stage_started_count**: `0`
- **status_counts**: `{'EXTERNAL_CONTEXT_AUTO_UPDATE': 1, 'DASHBOARD_SERVER_STARTED_BACKGROUND': 1, 'CONTINUOUS_STARTED': 1, 'CYCLE_STARTED': 2, 'PARALLEL_SYMBOL_SCAN_STARTED': 2, 'LIVE_SNAPSHOT_STAGE_STARTED': 8, 'LIVE_SNAPSHOT_STAGE_COMPLETED': 8, 'SYMBOL_SCAN_TIMEOUT_BREACHED': 4, 'SYMBOL_SCAN_COMPLETED': 4, 'CYCLE_SCAN_COMPLETED': 2}`
- **symbol_scan_completed_count**: `4`
- **symbols_seen**: `['BANKNIFTY', 'NIFTY']`

## Findings

| Check | Status | Evidence | Detail |
|---|---:|---:|---|
| dashboard_background_started | PASS | 1 | Dashboard should run in background mode for scan+dashboard profile. |
| continuous_started | PASS | 1 | Continuous scanner must start after dashboard background launch. |
| cycle_started | PASS | 2 | At least one market scan cycle should start. |
| parallel_symbol_scan_started | PASS | 2 | NIFTY/BANKNIFTY parallel scan should start. |
| live_quote_completed | PASS | 8 | Kite index/option quote stages should complete when token/data are healthy. |
| decision_pipeline_stage_trace | FAIL | 0 | Decision pipeline should emit sub-stage STARTED and COMPLETED records. |
| symbol_completion_timings | FAIL | 4 | NIFTY: empty stage_timings_ms; NIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE; BANKNIFTY: empty stage_timings_ms; BANKNIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE; NIFTY: empty stage_timings_ms; NIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE; BANKNIFTY: empty stage_timings_ms; BANKNIFTY: broad timeout stage DECISION_PIPELINE_RUN_ONCE |
| timeout_and_data_unsafe_risk_semantics | FAIL | 4 | blocked decision has approved/allow risk semantics: NIFTY; blocked decision has approved/allow risk semantics: BANKNIFTY; blocked decision has approved/allow risk semantics: NIFTY; blocked decision has approved/allow risk semantics: BANKNIFTY; timeout diagnostic empty stage_timings_ms: NIFTY; timeout diagnostic broad active_stage: NIFTY; timeout diagnostic missing BLOCK action: NIFTY; timeout diagnostic empty stage_timings_ms: BANKNIFTY; timeout diagnostic broad active_stage: BANKNIFTY; timeout diagnostic missing BLOCK action: BANKNIFTY; timeout diagnostic empty stage_timings_ms: NIFTY; timeout diagnostic broad active_stage: NIFTY; timeout diagnostic missing BLOCK action: NIFTY; timeout diagnostic empty stage_timings_ms: BANKNIFTY; timeout diagnostic broad active_stage: BANKNIFTY; timeout diagnostic missing BLOCK action: BANKNIFTY |
| selected_strategy_explainability | PASS | 40 | Null selected_strategy records have an explainable no-trade/block reason. |
| repeated_cycle_latency_trend | PASS | 4 | No strictly increasing repeated-cycle latency trend detected. |
| kite_auth_errors_absent | PASS | 0 | No Kite TokenException/Incorrect api_key evidence should appear. |

## Stage Timing Evidence

| Symbol | Cycle | Elapsed Seconds | SLA | Slowest Stage | Slowest Stage ms | Timing Keys |
|---|---:|---:|---|---|---:|---|
| NIFTY |  | 10.403 | BREACHED |  | 0.0 |  |
| BANKNIFTY |  | 14.777 | BREACHED |  | 0.0 |  |
| NIFTY |  | 9.29 | BREACHED |  | 0.0 |  |
| BANKNIFTY |  | 12.653 | BREACHED |  | 0.0 |  |
