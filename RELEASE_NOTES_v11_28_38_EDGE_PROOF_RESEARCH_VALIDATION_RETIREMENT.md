# OptionEdge_AI v11.28.38 — Edge Proof 2.0: Research, Validation & Retirement

## Scope
This patch upgrades the existing strategy edge proof layer into a full research-validation and strategy-governance layer without replacing the existing decision flow.

## What changed
- Added `optionedge_ai/research_validation/` with setup-level edge database, walk-forward validation, out-of-sample validation, bootstrap confidence, edge decay detection, false-positive review, missed-trade review, and strategy retirement governance.
- Extended the existing `StrategyEdgeProofEngine` instead of creating a competing decision path.
- PAPER and LIVE use the same evidence model. Governance states are:
  - `SHADOW_ONLY`
  - `PAPER_ALLOWED`
  - `RESTRICTED_LIVE`
  - `LIVE_ALLOWED`
  - `DISABLED`
- Added dashboard CSV output categories for research validation, approval status, walk-forward/OOS, edge decay, false positives, and missed trades.
- Added dashboard page under `Review, Replay & Research → Edge Proof 2.0`.
- Added Excel sheets for Edge Proof 2.0, Walk Forward/OOS Proof, and Edge Decay Review.
- Preserved current professional dashboard table/grid readability and selected-symbol filtering.
- Preserved uploaded `.vscode/launch.json`.
- Added config section `research_validation` without duplicate top-level YAML sections.

## Decision behavior
- Unknown edge remains shadow/paper validation, not unrestricted live.
- Weak edge is paper-only.
- Positive validated edge can become restricted-live.
- Strong edge can become live-allowed only if all runtime gates still pass.
- Edge decay or loss cluster can downgrade/disable the strategy.
- Broker/data/risk/capital/execution gates still remain mandatory.

## Validation
- Targeted tests: 3 passed.
- Full regression: 159 passed, 1 warning.
- compileall: passed.
- dashboard hard dry-run: passed.
- launch.json diff check: passed.
- config YAML parse check: passed.
