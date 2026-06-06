# Runtime Evidence Validation Report

Source: `/mnt/data/oe134_synthetic_5cycle_good_log.jsonl`
Parsed events: `42`
Overall status: **PASS**

## Summary

- **cycles_seen**: `['1', '2', '3', '4', '5']`
- **decision_stage_completed_count**: `5`
- **decision_stage_started_count**: `5`
- **status_counts**: `{'DASHBOARD_SERVER_STARTED_BACKGROUND': 1, 'CONTINUOUS_STARTED': 1, 'CYCLE_STARTED': 5, 'PARALLEL_SYMBOL_SCAN_STARTED': 5, 'LIVE_SNAPSHOT_STAGE_COMPLETED': 5, 'DECISION_PIPELINE_STAGE_STARTED': 5, 'DECISION_PIPELINE_STAGE_COMPLETED': 5, 'POST_DECISION_QUEUE_ACCEPTED': 5, 'SYMBOL_SCAN_COMPLETED': 10}`
- **symbol_scan_completed_count**: `10`
- **symbols_seen**: `['BANKNIFTY', 'NIFTY']`

## Findings

| Check | Status | Evidence | Detail |
|---|---:|---:|---|
| dashboard_background_started | PASS | 1 | Dashboard should run in background mode for scan+dashboard profile. |
| continuous_started | PASS | 1 | Continuous scanner must start after dashboard background launch. |
| cycle_started | PASS | 5 | At least one market scan cycle should start. |
| parallel_symbol_scan_started | PASS | 5 | NIFTY/BANKNIFTY parallel scan should start. |
| live_quote_completed | PASS | 5 | Kite index/option quote stages should complete when token/data are healthy. |
| decision_pipeline_stage_trace | PASS | 10 | Decision pipeline should emit sub-stage STARTED and COMPLETED records. |
| post_decision_queue_integrity | PASS | 0 | No post-decision queue AttributeError/failure converted into scan result. |
| timing_metric_schema | PASS | 0 | Timing metrics exclude strike/price/metadata values. |
| mtf_snapshot_latency | PASS | 0 | No repeated MTF timeout or over-budget snapshot_fetch evidence detected. |
| stage_tracker_consistency | PASS | 0 | Timeout stage tracker snapshots are ordered and decision-isolated. |
| post_decision_queue_semantics | PASS | 0 | Post-decision queue uses ACCEPTED vs WORK_* semantics. |
| kill_switch_hot_path_absent | PASS | 0 | Kill-switch audit persistence is not visible as a blocking hot-path stage. |
| trusted_scan_decisions_present | PASS | 0 | No cycle lost all trusted symbol scan decisions to watchdog timeout. |
| symbol_completion_timings | PASS | 10 | All symbol completion records have non-empty timings and no broad timeout stage. |
| timeout_and_data_unsafe_risk_semantics | PASS | 0 | Timeout/data-unsafe diagnostics are specific, timed, and fail-closed BLOCK. |
| selected_strategy_explainability | PASS | 42 | Null selected_strategy records have an explainable no-trade/block reason. |
| repeated_cycle_latency_trend | PASS | 10 | No strictly increasing repeated-cycle latency trend detected. |
| kite_auth_errors_absent | PASS | 0 | No Kite TokenException/Incorrect api_key evidence should appear. |

## Stage Timing Evidence

| Symbol | Cycle | Elapsed Seconds | SLA | Slowest Stage | Slowest Stage ms | Timing Keys |
|---|---:|---:|---|---|---:|---|
| NIFTY | 1 | 3.8 | OK | snapshot_fetch | 900.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| BANKNIFTY | 1 | 4.1 | OK | snapshot_fetch | 1000.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| NIFTY | 2 | 3.8 | OK | snapshot_fetch | 900.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| BANKNIFTY | 2 | 4.1 | OK | snapshot_fetch | 1000.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| NIFTY | 3 | 3.8 | OK | snapshot_fetch | 900.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| BANKNIFTY | 3 | 4.1 | OK | snapshot_fetch | 1000.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| NIFTY | 4 | 3.8 | OK | snapshot_fetch | 900.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| BANKNIFTY | 4 | 4.1 | OK | snapshot_fetch | 1000.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| NIFTY | 5 | 3.8 | OK | snapshot_fetch | 900.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
| BANKNIFTY | 5 | 4.1 | OK | snapshot_fetch | 1000.0 | chart_intelligence, post_decision_logging_enqueue, snapshot_fetch |
