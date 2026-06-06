# Runtime Evidence Validation Report

Source: `/mnt/data/console_2026-06-02(3).log`
Parsed events: `382`
Overall status: **FAIL**

## Summary

- **cycles_seen**: `['1', '2', '3', '4']`
- **decision_stage_completed_count**: `124`
- **decision_stage_started_count**: `124`
- **status_counts**: `{'EXTERNAL_CONTEXT_AUTO_UPDATE': 4, 'DASHBOARD_SERVER_STARTED_BACKGROUND': 1, 'CONTINUOUS_STARTED': 1, 'CYCLE_STARTED': 4, 'PARALLEL_SYMBOL_SCAN_STARTED': 4, 'DECISION_PIPELINE_STARTED': 8, 'DECISION_PIPELINE_STAGE_STARTED': 124, 'LIVE_SNAPSHOT_STAGE_STARTED': 16, 'LIVE_SNAPSHOT_STAGE_COMPLETED': 16, 'SYMBOL_SCAN_STAGE_STARTED': 15, 'SYMBOL_SCAN_STAGE_FAILED': 8, 'SYMBOL_SCAN_STAGE_COMPLETED': 7, 'DECISION_PIPELINE_STAGE_COMPLETED': 124, 'DECISION_PIPELINE_STAGE_SLOW': 9, 'DECISION_PIPELINE_STAGE_SKIPPED': 8, 'DECISION_PIPELINE_COMPLETED': 8, 'SYMBOL_SCAN_EXCEPTION': 5, 'SYMBOL_SCAN_COMPLETED': 8, 'CYCLE_SCAN_COMPLETED': 4, 'SYMBOL_SCAN_TIMEOUT_BREACHED': 3, 'SYMBOL_SCAN_STAGE_SKIPPED': 1}`
- **symbol_scan_completed_count**: `8`
- **symbols_seen**: `['BANKNIFTY', 'NIFTY']`

## Findings

| Check | Status | Evidence | Detail |
|---|---:|---:|---|
| dashboard_background_started | PASS | 1 | Dashboard should run in background mode for scan+dashboard profile. |
| continuous_started | PASS | 1 | Continuous scanner must start after dashboard background launch. |
| cycle_started | PASS | 4 | At least one market scan cycle should start. |
| parallel_symbol_scan_started | PASS | 4 | NIFTY/BANKNIFTY parallel scan should start. |
| live_quote_completed | PASS | 16 | Kite index/option quote stages should complete when token/data are healthy. |
| decision_pipeline_stage_trace | PASS | 248 | Decision pipeline should emit sub-stage STARTED and COMPLETED records. |
| post_decision_queue_integrity | FAIL | 10 | NIFTY: missing _enqueue_no_execution_post_decision; NIFTY: post-decision queue AttributeError; BANKNIFTY: missing _enqueue_no_execution_post_decision; BANKNIFTY: post-decision queue AttributeError; BANKNIFTY: missing _enqueue_no_execution_post_decision; BANKNIFTY: post-decision queue AttributeError; BANKNIFTY: missing _enqueue_no_execution_post_decision; BANKNIFTY: post-decision queue AttributeError; BANKNIFTY: missing _enqueue_no_execution_post_decision; BANKNIFTY: post-decision queue AttributeError |
| timing_metric_schema | FAIL | 12 | BANKNIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; BANKNIFTY: impossible slowest_stage_ms 53800.0; NIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; NIFTY: impossible slowest_stage_ms 23450.0; BANKNIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; NIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; BANKNIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; NIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; NIFTY: impossible slowest_stage_ms 23450.0; BANKNIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; NIFTY: slowest_stage is metadata snapshot_provider.selected_atm_strike; NIFTY: impossible slowest_stage_ms 23450.0 |
| mtf_snapshot_latency | FAIL | 10 | BANKNIFTY 1m: repeated MTF timeout count=4; cache/cooldown should prevent repeated penalty; NIFTY 1m: repeated MTF timeout count=4; cache/cooldown should prevent repeated penalty; NIFTY: snapshot_fetch over budget 3842.801ms; BANKNIFTY: snapshot_fetch over budget 3636.101ms; NIFTY: snapshot_fetch over budget 3899.588ms; BANKNIFTY: snapshot_fetch over budget 3930.4ms; NIFTY: snapshot_fetch over budget 4646.486ms; BANKNIFTY: snapshot_fetch over budget 4093.402ms; NIFTY: snapshot_fetch over budget 3612.545ms; BANKNIFTY: snapshot_fetch over budget 3650.984ms |
| symbol_completion_timings | PASS | 8 | All symbol completion records have non-empty timings and no broad timeout stage. |
| timeout_and_data_unsafe_risk_semantics | PASS | 3 | Timeout/data-unsafe diagnostics are specific, timed, and fail-closed BLOCK. |
| selected_strategy_explainability | PASS | 394 | Null selected_strategy records have an explainable no-trade/block reason. |
| repeated_cycle_latency_trend | PASS | 8 | No strictly increasing repeated-cycle latency trend detected. |
| kite_auth_errors_absent | PASS | 0 | No Kite TokenException/Incorrect api_key evidence should appear. |

## Stage Timing Evidence

| Symbol | Cycle | Elapsed Seconds | SLA | Slowest Stage | Slowest Stage ms | Timing Keys |
|---|---:|---:|---|---|---:|---|
| NIFTY | 1 | 7.407 | BREACHED | snapshot_fetch | 3842.801 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 1 | 7.567 | BREACHED | snapshot_fetch | 3636.101 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| NIFTY | 2 | 8.677 | BREACHED | snapshot_fetch | 3899.588 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 2 | 9.036 | BREACHED | snapshot_fetch | 3930.4 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| NIFTY | 3 | 9.052 | BREACHED | snapshot_fetch | 4646.486 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 3 | 9.483 | BREACHED | snapshot_fetch | 4093.402 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| NIFTY | 4 | 8.706 | BREACHED | snapshot_fetch | 3612.545 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
| BANKNIFTY | 4 | 9.042 | BREACHED | snapshot_fetch | 3650.984 | ai_shadow_pre_strategy, chart_intelligence, data_quality, greeks_surface, market_playbook_selection, market_prediction, option_chain_build, post_decision_logging_enqueue, pre_strategy_truth, preflight, professional_context, regime_classifier |
