# OptionEdge_AI v11.28.66 Decision Truth Hardening Patch

## Scope
This patch resolves the major incorrect-decision risks identified in the audit by adding a fail-closed Decision Truth Guard and tightening market-data/option-chain/capital/dashboard governance.

## Implemented

1. **Real quote freshness enforcement**
   - Removed hardcoded `stale_seconds=0.0` from `LiveSnapshotProvider`.
   - Snapshot feed age now uses the maximum age across index quote and option-chain leg quote freshness.
   - Missing/unparseable quote timestamps are treated as stale/unsafe.

2. **Fallback IV / Greeks hard block**
   - Unified option-chain truth now treats config fallback IV as non-live Greeks when `quant_scenario.allow_config_fallback_iv=false`.
   - Rows using fallback IV no longer qualify as `LIVE_FULL`.
   - Option-chain gate rejects fallback-IV rows in PAPER/LIVE decision truth.

3. **Central Decision Truth Guard**
   - Added `optionedge_ai/decisioning/decision_truth_guard.py`.
   - Pre-strategy guard blocks unsafe data before strategy scoring.
   - Final candidate guard blocks unsafe selected legs before entry/execution approval.
   - Blocks fallback IV, partial option-chain rows, stale selected-leg quotes, missing OI/depth, invalid RR, same-day theta dominance, and same-day high-decay debit spreads.

4. **Decision pipeline integration**
   - `DecisionPipeline` now applies the guard in the real PAPER/LIVE decision path.
   - Rejection reasons are explicit and visible in decision metadata/explanations instead of becoming generic `NO_TRADE`.

5. **Capital quantity consistency guard**
   - Added `optionedge_ai/execution/capital_consistency_guard.py`.
   - After capital resize, every executable leg must match the approved quantity and lot math.
   - Prevents requested/approved/trade quantity mismatch from reaching execution.

6. **Dashboard command governance**
   - `/api/dashboard-command` is now POST-only.
   - Non-loopback command requests are blocked by default.
   - Optional token is supported through `OPTIONEDGE_DASHBOARD_COMMAND_TOKEN` / config.

7. **Configuration additions**
   - Added `decision_truth_hard_gate` config section.
   - Added dashboard command safety config.

8. **Regression tests**
   - Added tests for fallback IV block, stale selected-leg quote block, same-day high-decay debit spread block, option-chain fallback IV gate, and capital quantity consistency.

## Verification

- `python -m compileall -q optionedge_ai tests` passed.
- `pytest -q --tb=short` passed: **244 passed, 1 warning**.

## Remaining runtime verification

- Real Kite live quote timestamps must be verified locally with secure credentials.
- Telegram approval loop must be verified locally with secure credentials.
- Browser command POST flow should be verified in your running dashboard.
