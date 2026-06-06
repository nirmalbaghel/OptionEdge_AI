# OptionEdge_AI v11_28_136 Phase 0 - Source Map & Guardrails

## Purpose
This phase introduces a source-map and guardrail baseline for the institutional remediation roadmap. It intentionally does not change trading behavior.

## Hot Path Source Map

| Layer | Module | Class/Function | Risk Area | Next Fix Phase |
|---|---|---|---|---|
| Orchestration | optionedge_ai/orchestration/app_orchestrator.py | AppOrchestrator.run_cycle | fixed-order future collection, timeout synthetic decision | Phase 3 |
| Orchestration | optionedge_ai/orchestration/app_orchestrator.py | AppOrchestrator.run_once | post-decision side effects in hot path | Phase 4 |
| Orchestration | optionedge_ai/orchestration/app_orchestrator.py | _log_data_unsafe_fast_fail_decision | synchronous data-unsafe logging/alerts | Phase 4 |
| Orchestration | optionedge_ai/orchestration/app_orchestrator.py | _timeout_decision | timeout pollutes regime output | Phase 3 |
| Orchestration | optionedge_ai/orchestration/app_orchestrator.py | _complete_record | BREACHED vs timeout_breached inconsistency | Phase 3 |
| Decision | optionedge_ai/orchestration/decision_pipeline.py | DecisionPipeline.run_once | large serial control flow and broad snapshot_fetch stage | Phase 1/5 |
| Data | optionedge_ai/data/live_snapshot_provider.py | LiveSnapshotProvider.get_snapshot/_from_kite | snapshot fetch hot path | Phase 1 |
| Data | optionedge_ai/data/live_snapshot_provider.py | _build_rows_from_master_and_quote | raw option row cache and static/live mixing | Phase 1 |
| Data | optionedge_ai/data/live_snapshot_provider.py | _kite_quote_with_timing | per-call executor wrapper | Phase 1/2 |
| Data | optionedge_ai/data/live_snapshot_provider.py | _build_mtf_from_kite | hot-path MTF fetch/skip | Phase 5 |
| Options Truth | optionedge_ai/options_intelligence/live_option_chain_data_truth.py | LiveOptionChainDataTruthEngine.build_from_raw_rows/_evaluate_gate | all-or-nothing depth gate | Phase 2 |
| Options Truth | optionedge_ai/options_intelligence/live_option_chain_data_truth.py | LiveOptionChainDataTruthEngine._enrich_side | IV/Greeks before fatal depth gate | Phase 2 |
| Broker Truth | optionedge_ai/data_truth/market_data_truth_engine.py | _broker_quote_check | direct quote call / duplicate depth parsing | Phase 2 |
| Logging | optionedge_ai/logging_store/log_router.py | log/_log_sync/_enqueue_hot_path_log | force-sync observability risk | Phase 4 |
| Logging | optionedge_ai/logging_store/csv_store.py | _append_with_union_header | dynamic CSV schema rewrite risk | Phase 4 |
| Decisioning | optionedge_ai/decisioning/rejection_classifier.py | classify | UNCLASSIFIED_REJECTION for known reasons | Phase 5 |
| Dashboard | optionedge_ai/realtime_dashboard/data_service.py | dashboard_payload | dashboard/log I/O contention risk | Phase 6 |

## Guardrail Expectations
- Do not increase timeout thresholds to hide performance defects.
- Do not use fake bid/ask from LTP.
- Keep DecisionTruth separate from ScanHealthTruth.
- Preserve .vscode/launch.json profiles.
- Every phase must ship a patch ZIP and completion report.


## PostDecision Baseline
PostDecision event handling must move to a non-blocking event bus in Phase 4.
