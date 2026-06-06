# OptionEdge_AI v11.28.41 — Self-Governance & Auto-Degradation Layer

## Purpose
This patch adds a central operating-mode controller without replacing the existing trading flow. The goal is to make OptionEdge_AI safer without turning it into an unnecessary no-trade machine.

## Added
- `optionedge_ai/self_governance/`
  - `models.py`
  - `system_health_score.py`
  - `self_governance_engine.py`
- Central modes:
  - `NORMAL`
  - `CAUTION`
  - `DEFENSIVE`
  - `PAUSED`
  - `EMERGENCY`
- Configurable authority:
  - `OFF`
  - `ADVISORY`
  - `PAPER_GATE`
  - `LIVE_GATE`
  - `FAIL_CLOSED`
- Anti-tradeless behavior:
  - Warnings first reduce size or strategy scope.
  - Critical broker/data/execution/protection/kill-switch conditions still fail closed.
- Lot-safe size multiplier support.
- Dashboard page:
  - `System, Safety & Reports → Self Governance`
- Excel sheets:
  - `Self Governance`
  - `Self Governance Signals`

## Dashboard
The dashboard preserves the existing professional grid/table readability standard and selected-symbol filtering.

## Validation
- Targeted self-governance tests: passed
- Full regression: `168 passed, 1 warning`
- `compileall`: passed
- Dashboard hard dry-run: passed
- `.vscode/launch.json` diff check: passed
- Config YAML + duplicate top-key check: passed
