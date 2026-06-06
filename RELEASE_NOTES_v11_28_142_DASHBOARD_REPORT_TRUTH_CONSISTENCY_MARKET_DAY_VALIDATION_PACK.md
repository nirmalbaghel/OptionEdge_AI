# RELEASE NOTES v11.28.142

## Phase 6 - Dashboard/Report Truth Consistency + Market-Day Validation Pack

Base: `OptionEdge_AI_v11_28_141_Context_MTF_Rejection_Expiry_Intelligence_Hardening_REVERIFIED.zip`

Implemented:
- `DashboardTruthConsistencyAdapter` for decision/scan/data-truth/dashboard-safe projection.
- Runtime evidence summary builder for log-like records without broker access.
- Safe PAPER-only market-day validation pack.
- Dashboard payload wiring through `dashboard_truth_consistency` top-level payload and table rows.
- Remediation tests for truth separation, no fake validation evidence, selected strategy display, risk NOT_EVALUATED capital display, and regression preservation.

Safety:
- No timeout threshold increase.
- No LIVE run or real order path added.
- No fake market-day evidence.
- No LTP-as-bid/ask regression.
- `.vscode/launch.json` preserved.

Tests:
- `python -m pytest tests/remediation -q`
- Result: `102 passed in 2.94s`
