# OptionEdge_AI v11_28_103 — Paper Trade Lifecycle Truth + Position Protection Reliability

## Summary
This patch upgrades PAPER execution from a simple virtual fill into an audit-grade paper lifecycle record. PAPER entries now require approved executable spread truth, persist leg-level spread details, block capital immediately through persisted open positions, mark protection/fill/SL/target verification state, separate open/unbooked vs closed/booked truth, and support hard exits when spread value collapses.

## Key changes
- Added `optionedge_ai/execution/paper_trade_lifecycle_truth.py`.
- Upgraded `PaperExecutor` to reject missing executable spread truth and populate PAPER lifecycle fields.
- Extended `TradeLogRecord` with lifecycle, capital, protection, leg-detail, and spread-value fields.
- Upgraded `PositionLifecycleTracker` to persist PAPER lifecycle metadata and recovery-safe open positions.
- Added protection-missing/fill-unverified/SL-target-unverified pre-execution blocking in `PreExecutionPositionGate`.
- Extended SQLite trade audit columns for lifecycle and spread truth fields.
- Added focused tests in `tests/test_v11_28_103_paper_lifecycle_truth.py`.

## Verification
- `python -m compileall -q optionedge_ai` — PASSED
- Focused regression suite — 25 PASSED
- `python -m optionedge_ai.main --help` — PASSED

## Honest limitations
Live-market runtime, dashboard visual rendering, and live broker validation are NOT VERIFIABLE in this environment and require user-machine validation.
