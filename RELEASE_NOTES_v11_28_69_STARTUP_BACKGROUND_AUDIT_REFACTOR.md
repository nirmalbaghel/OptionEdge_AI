# v11.28.69 - Startup Performance + Background Audit Refactor

## Purpose
Move heavy unified truth/static architecture audits out of the trading startup critical path so OptionEdge_AI can start quickly during market hours.

## Changes
- Added `BackgroundJobManager` daemon scheduler.
- Scheduled Unified Truth read-only audit as a delayed background job.
- Wrote full audit details to `data/reports/unified_truth_audit/` instead of logging every finding through the heavy LogRouter path.
- Added `data/state/background_jobs_status.json` for dashboard/ops visibility.
- Kept `unified_truth.audit.run_on_start: false` for normal startup.
- Added config controls for `run_in_background`, `initial_delay_seconds`, `interval_minutes`, `max_runtime_seconds`, `log_each_finding`, and `report_dir`.
- Moved `--refresh-instruments` into a true CLI fast path before external context, dashboard, and AppOrchestrator startup.

## Safety
- No PAPER/LIVE order-routing behavior changed.
- Background audit is read-only and non-blocking.
- Blank Kite credentials still block instrument refresh with a clean message.
- Audit errors are reported as `ERROR_NON_BLOCKING` and never pause trading by themselves.
