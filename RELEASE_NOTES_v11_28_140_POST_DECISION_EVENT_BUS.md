# OptionEdge_AI v11_28_140 - Post-Decision Event Bus + Non-Blocking Observability Boundary

## Base
`OptionEdge_AI_v11_28_139_DecisionTruth_ScanHealth_Deadline_Aware_Pipeline_REVERIFIED.zip`

## Summary
Phase 4 introduces a bounded `PostDecisionEventBus` and `DecisionLifecycleEvent` model so scanner hot paths enqueue compact lifecycle events instead of synchronously performing logging/dashboard/alert/archive side effects.

## Key Changes
- Added `optionedge_ai/orchestration/post_decision_event_bus.py`.
- Wired `AppOrchestrator` to create and use `PostDecisionEventBus`.
- Refactored DATA_UNSAFE fast-fail post-decision side effects into async lifecycle event enqueue.
- Refactored no-execution post-decision queue path away from direct print/flush and per-call worker submission.
- Added TIMEOUT_SCAN_HEALTH lifecycle event from timeout decision creation.
- Added LATE_DECISION_AUDIT_ONLY lifecycle event with alerts disabled.
- Added event-bus metrics for queue size, accepted/rejected/dropped, worker processed/failed, and backpressure.
- Added Phase 4 remediation tests.

## Safety
- No timeout thresholds increased.
- No fake market data, fake bid/ask, fake Greeks, or dummy rows added.
- No real order code path added.
- Phase 1/2/3 remediation tests remain passing.
- `.vscode/launch.json` was preserved.
