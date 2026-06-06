# OptionEdge_AI v11.28.54 — Unified Truth Hard Enforcement Mode

## Purpose
This patch implements the next Unified Truth phase after read-only audit, central publish, and central read mode:

> Critical missing/stale/partial central truth must block trade execution before any PAPER or LIVE order path.

The change is intentionally pre-order and fail-closed. It does not replace specialist engines; it enforces that their outputs are centrally published, strong enough, and safe to execute.

## Implemented

### 1. Hard Enforcement Mode
Added `optionedge_ai/unified_truth/unified_truth_enforcement.py` with:

- `UnifiedTruthHardEnforcer`
- `UnifiedTruthHardEnforcementResult`
- Stage-aware pre-order gate: `PRE_ORDER_HARD_ENFORCEMENT`
- Same PAPER/LIVE safety contract
- No fake/dummy data
- No silent private/fallback data approval

### 2. Pre-order fail-closed gate
The hard gate is wired into `AppOrchestrator` after:

- symbol/lot resolution
- data-truth checks
- position/duplicate-trade gate
- capital gate
- post-capital data-truth recheck

and before:

- self-governance continuation
- Telegram/mobile confirmation
- governance pre-order audit
- smart execution evaluation
- order routing/execution

If any required pre-order truth layer is missing, stale, partial, blocked, or below score tolerance, execution is blocked with `UNIFIED_TRUTH_HARD_ENFORCEMENT_BLOCK`.

### 3. Required pre-order truth layers
The hard gate checks:

- Instrument Master Truth
- Market Session Truth
- Candle / MTF Truth
- Market Data Truth
- Option Chain / OI / Greeks Truth
- Strategy Signal Truth
- Decision Explanation Truth
- Risk / Capital Truth
- Common Data Quality Gate
- Config / Runtime Mode Truth

Optional/observed layers such as AI prediction, broker position, lifecycle, P&L, alerts, reports and audit remain visible but do not incorrectly require post-order facts before the order exists.

### 4. Dashboard visibility
Unified Truth Hub now includes:

- Hard Enforcement Mode
- Hard Enforcement Layer Checks
- Unified Truth Execution Blocks

All rows are selected-symbol scoped through existing dashboard filtering.

### 5. Excel export
New sheets added:

- Unified Hard Enforcement
- Unified Hard Layers
- Unified Execution Blocks

### 6. Flow safety
Preserved:

- Existing PAPER/LIVE flow
- Existing dashboard look and feel
- Existing global CSS
- Existing risk/data-truth/broker/governance/kill-switch gates
- Existing config/app_config.yaml
- Existing .vscode/launch.json

## Validation

- Python compile passed
- New hard-enforcement unit tests passed
- Full regression passed: 201 passed, 1 warning
- Config hash unchanged from v11.28.53
- .vscode/launch.json hash unchanged from v11.28.53

## Important behavior change
Trade frequency may reduce if live central truth is incomplete. This is expected institutional behavior, not a weakness:

- Dashboard/report may show partial truth
- Decision audit may preserve partial truth
- Execution is blocked until required truth is live/approved

This prevents: dashboard partial but decision allowed, stale private fallback approval, and incomplete option-chain/truth-based execution.
