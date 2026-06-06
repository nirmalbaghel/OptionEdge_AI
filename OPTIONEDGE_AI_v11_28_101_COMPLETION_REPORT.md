# OptionEdge_AI v11_28_101 Completion Report

## Patch
**Market Scan Latency + Executable Strategy Selection Root-Cause Correction**

## Base
`OptionEdge_AI_v11_28_100_Dashboard_Design_Intent_Verification_Fixes.zip`

## Executive Summary
This patch addresses the two confirmed root causes from the live runtime logs:

1. **Market scan latency after decision creation**: NO_TRADE / REJECTED post-decision side effects are now queued through a background post-decision writer instead of blocking the NIFTY/BANKNIFTY market scan hot path.
2. **Strategy selection explainability and executable-universe mismatch**: all 20 research strategies remain auditable, but PAPER/LIVE final ranking now enforces a broker-safe, small-capital-safe executable strategy universe. Dynamic hedge / margin-heavy / unsupported strategies such as `gamma_scalping` are blocked from final executable ranking unless explicitly enabled and supported.

## Files Modified
- `optionedge_ai/orchestration/app_orchestrator.py`
- `optionedge_ai/orchestration/decision_pipeline.py`
- `optionedge_ai/decisioning/rejection_classifier.py`
- `optionedge_ai/contracts/models.py`
- `config/app_config.yaml`
- `tests/test_v11_28_101_latency_strategy_selection.py`

## Performance Fixes
- Added `post_decision_side_effects.async_no_execution` config.
- Added single-worker `PostDecisionWriter` path for non-execution decisions.
- NO_TRADE / REJECTED decisions now return after enqueueing non-critical side effects.
- Non-critical post-decision outputs moved off the symbol scan hot path:
  - decision summary rows
  - decision raw JSONL
  - professional context raw JSONL
  - chart event storage
  - no-trade alert audit
  - strategy rejection matrix rows
  - dashboard/analytics rows
- Added explicit post-decision stages:
  - `POST_DECISION_SUMMARY_QUEUE`
  - `POST_DECISION_DONE`
- Fixed console `stage_timings_ms` extraction to read from `decision_latency_summary.stage_timings_ms` when direct snapshot timings are absent.

## Strategy Selection Fixes
- Added executable strategy universe separation:
  - Research universe keeps all 20 strategies.
  - Final PAPER/LIVE executable universe prioritizes small-capital-safe strategies.
- Default executable universe:
  - `bull_call_spread`
  - `bear_put_spread`
  - `debit_spread_momentum`
  - `bear_call_spread`
  - `bull_put_spread`
  - `iron_condor`
  - `iron_fly`
- Default execution-blocked strategies:
  - `gamma_scalping`
  - `synthetic_future_arbitrage`
  - `ratio_spread`
  - `expiry_pinning`
  - `delta_neutral_short_straddle`
  - `delta_neutral_short_strangle`
- Added derived strategy context mapping:
  - `BEARISH_DIRECTIONAL_HIGH_VOL`
  - `BULLISH_DIRECTIONAL_HIGH_VOL`
  - `CHOPPY_HIGH_VOL_WAIT`
- HIGH_VOL + BEARISH now boosts executable bearish defined-risk strategies instead of letting `gamma_scalping` dominate execution ranking.

## Explainability Fixes
- Added full strategy rejection matrix into `decision_intelligence.strategy_rejection_matrix`.
- Added background logging for `strategy_rejection_matrix` rows.
- Added explicit StrategyDecision fields:
  - `selected_strategy_source`
  - `strategy_approval_status`
  - `approved_executable_strategy`
  - `best_rejected_strategy`
  - `final_trade_status`
  - `strategy_rejection_matrix`
- `selected_strategy` is no longer allowed to remain null:
  - approved case: approved executable strategy
  - rejected case: best rejected candidate
  - no-candidate case: `NO_STRATEGY_CANDIDATE`

## Risk / Score Semantics Fixes
- Added `PortfolioRiskSnapshot.not_evaluated()` and `.blocked()` helpers.
- If no executable strategy is approved, the risk snapshot is changed to:
  - `approved = False`
  - `status = NOT_EVALUATED`
  - `action = BLOCK`
- Added score split fields in decision intelligence:
  - `market_setup_score`
  - `best_candidate_score`
  - `approved_executable_strategy_score`
  - `final_trade_score`

## Rejection Classification Fixes
- Fixed `RejectionClassifier` so strategy names containing `spread` no longer automatically trigger `SPREAD_FAILURE`.
- `SPREAD_FAILURE` now maps only to real executable spread issues such as bid/ask spread, spread leg validation, spread width, executable spread price, spread RR, or spread cost.
- Added specific rejection codes:
  - `NO_APPROVED_EXECUTABLE_STRATEGY`
  - `STRATEGY_NOT_EXECUTION_ENABLED`
  - `STRATEGY_SCORE_BELOW_THRESHOLD`
  - `FAR_EXPIRY_MISSING`
  - `SMALL_CAPITAL_BLOCKED`
  - `DYNAMIC_HEDGE_RUNTIME_NOT_READY`
  - `DIRECTIONAL_CONTEXT_NOT_CONFIRMED`

## Tests Added
- `tests/test_v11_28_101_latency_strategy_selection.py`

## Validation Run
### Compile
`python -m compileall -q optionedge_ai`

Result: **PASSED**

### Focused Regression Tests
Command:

```bash
PYTHONPATH=. pytest -q \
  tests/test_v11_28_101_latency_strategy_selection.py \
  tests/test_v11_28_43_decision_explainability_watch.py \
  tests/test_v11_2_eligibility_rejection.py \
  tests/test_patch77_live_snapshot_sla.py \
  tests/test_patch80_parallel_fast_scan.py
```

Result: **16 passed**

### CLI Dry Run / Safe Smoke Check
Command:

```bash
python -m optionedge_ai.main --help
```

Result: **PASSED**

### Full Test Suite Note
A raw `pytest -q` run without `PYTHONPATH=.` produced collection import errors for nested dashboard/intelligence/replay tests due to import path/package discovery in the execution environment. The targeted regression run with `PYTHONPATH=.` passed. No real orders were placed.

## Safety
- No real order path was executed.
- LIVE broker/order routing logic was not loosened.
- `gamma_scalping` was not force-approved.
- Thresholds were not blindly reduced.
- Timeout was not increased as a fix.
- Fake/dummy market data was not added.

## Next Task Prompt

You are a senior-most institutional options trading system architect, Indian NSE index-options expert, production Python engineer, spread execution engineer, risk-governance engineer, broker-truth engineer, and root-cause-first debugging expert.

Project: OptionEdge_AI

Latest base source:
OptionEdge_AI_v11_28_101_Market_Scan_Latency_Strategy_Selection_Fix.zip

Start only this patch:

OptionEdge_AI v11_28_102 — Executable Spread Truth + Small-Capital Strategy Approval Hardening

Primary Goal:
Turn the now-explainable strategy candidate into a real executable options spread decision. The system must not only say `bear_put_spread` / `bull_call_spread` / `debit_spread_momentum`; it must validate actual option legs, bid/ask executable prices, liquidity, premium affordability, RR/POP/EV, expiry risk, and capital safety before approval.

Mandatory development rules:
- Do not add fake/dummy data.
- Do not hide errors with NO_TRADE.
- Do not lower thresholds blindly.
- Do not force approve any strategy.
- Reuse and modify existing modules/classes/functions where they already exist.
- Preserve dashboard table readability and selected-symbol filtering.
- Preserve `.vscode/launch.json`.
- PAPER and LIVE must use the same decision path, with LIVE safety/broker/data truth gates preserved.
- No real orders during tests.
- **After completing this task, automatically provide the next detailed development prompt for the following task/patch without any if, but, or conditional wording. This rule is mandatory and must be followed at every task completion.**

P0 Scope:
1. Deep-scan existing strike selection, executable pricing, RR/POP/EV, liquidity, expiry selection, and capital gate modules.
2. Reuse existing modules instead of creating duplicate logic.
3. Ensure selected strategy must produce a complete leg-level spread candidate before approval.
4. Validate:
   - strike uniqueness
   - correct CE/PE side
   - correct buy/sell side
   - nearest/selected expiry truth
   - bid/ask executable price
   - max bid/ask spread
   - minimum volume/OI/bid quantity/ask quantity
   - premium affordability
   - debit/credit correctness
   - max loss / max profit
   - RR / POP / EV
   - theta / same-day expiry / premium decay risk
   - lot-size alignment
   - capital required / capital available
5. Add explicit rejection codes:
   - EXECUTABLE_PRICE_MISSING
   - BID_ASK_SPREAD_TOO_WIDE
   - LOW_OPTION_LIQUIDITY
   - PREMIUM_TOO_EXPENSIVE
   - RR_BELOW_THRESHOLD
   - POP_EV_UNRELIABLE
   - EXPIRY_DECAY_RISK_HIGH
   - SAME_DAY_EXPIRY_BLOCKED
   - CAPITAL_INSUFFICIENT
   - LOT_SIZE_INVALID
6. Dashboard/report must show the selected/best rejected strategy with leg-level reason.
7. Add tests and safe dry-run validation.

Acceptance Criteria:
- Strategy approval never happens without executable spread legs.
- Strategy rejection clearly explains leg/price/liquidity/RR/capital/expiry failure.
- PAPER/LIVE use the same spread-truth path.
- No real order is placed during tests.
- Completion report and next detailed prompt are delivered automatically.
