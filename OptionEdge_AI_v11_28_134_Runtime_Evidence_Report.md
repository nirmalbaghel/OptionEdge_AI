# Runtime Evidence Validation Report

Source: `/mnt/data/console_2026-06-02(5).log`
Parsed events: `481`
Overall status: **FAIL**

## Summary

- **cycles_seen**: `['1', '2', '3', '4', '5']`
- **decision_stage_completed_count**: `148`
- **decision_stage_started_count**: `148`
- **status_counts**: `{'EXTERNAL_CONTEXT_AUTO_UPDATE': 1, 'DASHBOARD_SERVER_STARTED_BACKGROUND': 1, 'CONTINUOUS_STARTED': 1, 'CYCLE_STARTED': 5, 'PARALLEL_SYMBOL_SCAN_STARTED': 5, 'DECISION_PIPELINE_STARTED': 10, 'DECISION_PIPELINE_STAGE_STARTED': 148, 'LIVE_SNAPSHOT_STAGE_STARTED': 20, 'LIVE_SNAPSHOT_STAGE_COMPLETED': 20, 'MTF_HISTORICAL_FETCH_CACHE_MISS': 11, 'SYMBOL_SCAN_STAGE_STARTED': 11, 'MTF_HISTORICAL_FETCH_FAILED': 4, 'MTF_HISTORICAL_FETCH_DEGRADED': 4, 'SYMBOL_SCAN_TIMEOUT_BREACHED': 7, 'MTF_HISTORICAL_FETCH_COMPLETED': 7, 'DECISION_PIPELINE_STAGE_COMPLETED': 148, 'DECISION_PIPELINE_STAGE_SLOW': 11, 'SYMBOL_SCAN_COMPLETED': 10, 'DECISION_PIPELINE_STAGE_SKIPPED': 10, 'DECISION_PIPELINE_COMPLETED': 10, 'POST_DECISION_QUEUE_ENQUEUE_STARTED': 10, 'CYCLE_SCAN_COMPLETED': 5, 'POST_DECISION_QUEUE_ENQUEUE_COMPLETED': 8, 'MTF_HISTORICAL_FETCH_COOLDOWN_SKIP': 4, 'MTF_HISTORICAL_FETCH_CACHE_HIT': 5}`
- **symbol_scan_completed_count**: `10`
- **symbols_seen**: `['BANKNIFTY', 'NIFTY']`

## Findings

| Check | Status | Evidence | Detail |
|---|---:|---:|---|
| dashboard_background_started | PASS | 1 | Dashboard should run in background mode for scan+dashboard profile. |
| continuous_started | PASS | 1 | Continuous scanner must start after dashboard background launch. |
| cycle_started | PASS | 5 | At least one market scan cycle should start. |
| parallel_symbol_scan_started | PASS | 5 | NIFTY/BANKNIFTY parallel scan should start. |
| live_quote_completed | PASS | 20 | Kite index/option quote stages should complete when token/data are healthy. |
| decision_pipeline_stage_trace | PASS | 296 | Decision pipeline should emit sub-stage STARTED and COMPLETED records. |
| post_decision_queue_integrity | PASS | 0 | No post-decision queue AttributeError/failure converted into scan result. |
| timing_metric_schema | PASS | 0 | Timing metrics exclude strike/price/metadata values. |
| mtf_snapshot_latency | FAIL | 5 | NIFTY 1m: repeated MTF timeout count=2; cache/cooldown should prevent repeated penalty; BANKNIFTY 1m: repeated MTF timeout count=2; cache/cooldown should prevent repeated penalty; BANKNIFTY: snapshot_fetch over budget 6905.31ms; BANKNIFTY: snapshot_fetch over budget 5484.127ms; BANKNIFTY: snapshot_fetch over budget 4798.636ms |
| stage_tracker_consistency | FAIL | 9 | NIFTY: DECISION_PIPELINE_TOTAL present in timeout completed_stages; NIFTY: future completed stage chart_intelligence after active volatility; NIFTY: DECISION_PIPELINE_TOTAL present in timeout completed_stages; NIFTY: future completed stage data_quality after active snapshot_fetch; BANKNIFTY: DECISION_PIPELINE_TOTAL present in timeout completed_stages; BANKNIFTY: future completed stage data_quality after active snapshot_fetch; NIFTY: DECISION_PIPELINE_TOTAL present in timeout completed_stages; BANKNIFTY: DECISION_PIPELINE_TOTAL present in timeout completed_stages; BANKNIFTY: future completed stage chart_intelligence after active volatility |
| post_decision_queue_semantics | FAIL | 1 | legacy ENQUEUE_STARTED/COMPLETED queue labels found; use ACCEPTED/WORK_* split |
| kill_switch_hot_path_absent | FAIL | 2 | NIFTY: KILL_SWITCH_LOG_WRITE in hot path timeout; NIFTY: KILL_SWITCH_LOG_WRITE in hot path timeout |
| trusted_scan_decisions_present | FAIL | 3 | cycle 1: no trusted symbol scan decisions; cycle 3: no trusted symbol scan decisions; cycle 5: no trusted symbol scan decisions |
| symbol_completion_timings | PASS | 10 | All symbol completion records have non-empty timings and no broad timeout stage. |
| timeout_and_data_unsafe_risk_semantics | PASS | 7 | Timeout/data-unsafe diagnostics are specific, timed, and fail-closed BLOCK. |
| selected_strategy_explainability | PASS | 492 | Null selected_strategy records have an explainable no-trade/block reason. |
| repeated_cycle_latency_trend | PASS | 10 | No strictly increasing repeated-cycle latency trend detected. |
| kite_auth_errors_absent | PASS | 0 | No Kite TokenException/Incorrect api_key evidence should appear. |

## Stage Timing Evidence

| Symbol | Cycle | Elapsed Seconds | SLA | Slowest Stage | Slowest Stage ms | Timing Keys |
|---|---:|---:|---|---|---:|---|
| NIFTY | 1 | 9.995 | BREACHED | snapshot_fetch_in_progress_ms | 6527.922 | snapshot_fetch_in_progress_ms |
| BANKNIFTY | 1 | 14.003 | BREACHED | snapshot_fetch | 6905.31 | chart_intelligence, data_quality, greeks_surface, option_chain_build, professional_context_in_progress_ms, snapshot_fetch, volatility |
| NIFTY | 2 | 11.764 | BREACHED | snapshot_fetch | 3257.778 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 2 | 14.066 | BREACHED | decision_pipeline_total_ms | 6794.84 | ai_shadow_pre_strategy, candidate_ai_shadow, candidate_factory_eval, candidate_trade_precheck, chart_intelligence, data_quality, decision_compose, decision_pipeline_total_ms, entry_timing, executable_pricing, exit_intelligence, expiry_selection |
| NIFTY | 3 | 9.365 | BREACHED | snapshot_fetch_in_progress_ms | 3796.859 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 3 | 11.565 | BREACHED | snapshot_fetch | 5484.127 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| NIFTY | 4 | 6.42 | SLOW | decision_pipeline_total_ms | 3592.54 | ai_shadow_pre_strategy, candidate_ai_shadow, candidate_factory_eval, candidate_trade_precheck, chart_intelligence, data_quality, decision_compose, decision_pipeline_total_ms, entry_timing, executable_pricing, exit_intelligence, expiry_selection |
| BANKNIFTY | 4 | 6.997 | SLOW | decision_pipeline_total_ms | 2997.1 | ai_shadow_pre_strategy, candidate_ai_shadow, candidate_factory_eval, candidate_trade_precheck, chart_intelligence, data_quality, decision_compose, decision_pipeline_total_ms, entry_timing, executable_pricing, exit_intelligence, expiry_selection |
| NIFTY | 5 | 9.672 | BREACHED | snapshot_fetch | 1754.898 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 5 | 21.479 | BREACHED | snapshot_fetch | 4798.636 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
