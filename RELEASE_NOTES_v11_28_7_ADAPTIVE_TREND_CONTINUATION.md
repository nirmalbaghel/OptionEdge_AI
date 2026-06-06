# OptionEdge_AI v11.28.7 — Adaptive Trend Continuation Intelligence

This patch upgrades the system from fixed-threshold conservative rejection to context-aware institutional trade approval.

## Added

1. `trend_day_classifier.py`
   - Detects strong bullish/bearish trend days using MTF candles, chart direction, regime scores, prediction bias, and option-chain quality.
   - Classifies sessions as strong trend day, moderate trend day, range/chop day, or normal day.

2. `lunch_chop_context_analyzer.py`
   - Separates true lunch chop from healthy trend-day pullbacks.
   - Allows continuation review during lunch only when higher-timeframe structure remains aligned.

3. `trend_continuation_permission_engine.py`
   - Gives controlled permission for reduced-size continuation trades when trend-day, MTF, entry, premium, and risk conditions are jointly acceptable.
   - Blocks continuation override when fakeout/no-trade risk is high.

4. `adaptive_threshold_engine.py`
   - Replaces static score-only approval with market-condition-aware required score.
   - Keeps strict thresholds in chop/event/low-liquidity conditions.
   - Can lower threshold only for strong trend continuation with protective gates.
   - Can raise threshold or block entirely during event risk, true lunch chop, or poor liquidity.

5. `missed_opportunity_analyzer.py`
   - Adds dashboard/audit hint for possible over-conservative rejections.
   - Recommends re-check after next 1–3 candles when a strong trend continuation setup narrowly missed approval.

## Changed

- `trade_decision_intelligence_layer.py`
  - Integrated trend day, lunch context, continuation permission, adaptive threshold, and missed opportunity diagnostics.
  - Static 75/85 score gates are no longer blindly applied to every market condition.
  - Adaptive threshold owns final score gating.

- `decision_pipeline.py`
  - Final execution gate now reads `adaptive_required_execute_score` instead of always using fixed `trade_intelligence.min_execute_score`.
  - Allows `ALLOW_REDUCED_SIZE` only when adaptive engine approves.

- `app_orchestrator.py`
  - Candidate rows now expose adaptive required score, trend-day type, lunch context, and continuation permission.

- `html_page.py`
  - Dashboard candidate/strategy tables now show adaptive threshold and continuation context.

## Safety Rules Preserved

- Low liquidity or poor spread quality still blocks trades.
- High no-trade risk or event risk raises thresholds.
- Fakeout risk blocks continuation override.
- Threshold is reduced only when trend-day + continuation + risk gates pass.
- No manual threshold guessing is required.

## Validation

- Python compile check passed.
- Targeted tests passed.
- Added tests for adaptive threshold reduction and low-liquidity blocking.
