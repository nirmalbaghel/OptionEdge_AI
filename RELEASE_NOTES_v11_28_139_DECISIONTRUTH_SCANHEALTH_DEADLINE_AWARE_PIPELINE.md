# OptionEdge_AI v11_28_139 - DecisionTruth vs ScanHealthTruth + Deadline-Aware Pipeline

## Scope
Phase 3 separates immutable trading decision truth from scan/SLA health truth and adds deadline-aware scan context plumbing.

## Key Changes
- Added `optionedge_ai/orchestration/decision_scan_truth.py` with `DecisionTruth`, `ScanHealthTruth`, and `attach_truth()`.
- Added `optionedge_ai/orchestration/scan_deadline_context.py` with `ScanDeadlineContext` and `ScanDeadlineExceeded`.
- Extended `StrategyDecision` with backward-compatible `decision_truth` and `scan_health_truth` dictionaries.
- Added deadline checks around major `DecisionPipeline` and `LiveSnapshotProvider` boundaries.
- Updated `AppOrchestrator` timeout completion telemetry with `elapsed_breached`, `watchdog_triggered`, `timeout_breach_source`, and nested `scan_health_truth`.
- Updated synthetic timeout decision to use `NOT_EVALUATED_DUE_TO_TIMEOUT` instead of fake `SCAN_TIMEOUT_FAIL_CLOSED` regime/time segment.
- Marked late decisions after timeout as audit-only and no longer drops late decisions only because decision IDs differ.

## Safety Rules Preserved
- No timeout threshold increase.
- No fake market data.
- No fake bid/ask.
- No real order placement in tests.
- Existing launch.json preserved.
- Phase 1 cache tests and Phase 2 depth tests pass.

## Tests
`python -m pytest tests/remediation -q` -> 26 passed.
