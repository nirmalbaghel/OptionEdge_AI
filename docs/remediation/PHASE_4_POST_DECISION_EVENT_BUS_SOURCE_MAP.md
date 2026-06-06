# Phase 4 Source Discovery Map

## Reference files checked
- `OptionEdge_AI_Institutional_Issue_Analysis_and_Remediation_Blueprint.docx`
- `oe_error_summary.txt`

## Source areas inspected
- `optionedge_ai/orchestration/app_orchestrator.py`
  - `run_cycle`
  - `run_once`
  - `_log_data_unsafe_fast_fail_decision`
  - `_enqueue_no_execution_post_decision`
  - `_timeout_decision`
  - `_capture_late_decision_after_timeout`
  - `_decision_late_timeout_record`
  - `_complete_record`
- `optionedge_ai/orchestration/decision_scan_truth.py`
  - `DecisionTruth`
  - `ScanHealthTruth`
  - `attach_truth`
- `optionedge_ai/orchestration/scan_deadline_context.py`
  - `ScanDeadlineContext`
- `optionedge_ai/logging_store/log_router.py`
- `optionedge_ai/logging_store/csv_store.py`
- `optionedge_ai/realtime_dashboard/data_service.py`
- `.vscode/launch.json`

## Components reused
- Existing `DecisionTruth` and `ScanHealthTruth` from Phase 3.
- Existing `AppOrchestrator` decision paths.
- Existing `LogRouter` sinks for worker-side persistence.

## New component created
- `optionedge_ai/orchestration/post_decision_event_bus.py`

Justification: Phase 4 requires a dedicated bounded lifecycle-event queue with enqueue timeout, worker isolation, JSON-safe event schema, backpressure metrics, worker failure tracking, and stop/drain behavior. Existing no-execution executor was not sufficient because it still used scanner-path print/flush and did not unify DATA_UNSAFE/TIMEOUT/LATE paths.
