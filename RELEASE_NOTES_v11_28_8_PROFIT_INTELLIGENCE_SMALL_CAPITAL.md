# OptionEdge_AI v11.28.8 - Professional Profit Intelligence + Small Capital Mode

## Goal
Make the system more dynamic and market-condition-aware while staying safe for small capital. The patch focuses on profit opportunity quality, controlled follow-up, premium quality, capital-aware strategy selection, and broker execution discipline.

## New intelligence modules

- `capital_aware_strategy_selector.py`
  - Small-capital mode prefers defined-risk, low-quantity setups.
  - Blocks undefined-risk, complex, dynamic-hedge, arbitrage, margin-heavy, naked selling, wide-leg, illiquid, and high fakeout/no-trade-risk setups.
  - Enforces risk-to-capital awareness when RR/max-loss is available.

- `premium_quality_engine.py`
  - Checks whether option premium is actually worth trading.
  - Blocks expensive option buying when IV/theta risk is high and momentum/entry quality is weak.
  - Penalizes poor spread, weak liquidity, weak OI, and stale leg premiums.

- `trade_followup_engine.py`
  - Keeps near-miss setups on watch for the next 1-3 candles instead of forgetting them immediately.
  - Designed for “confirmation missing” and “score just below threshold” cases.

- `market_memory_engine.py`
  - Adds full-day memory context: bullish trend day, bearish trend day, range-bound day.
  - Helps the system distinguish healthy trend pullback from random chop.

- `position_scaling_engine.py`
  - Allows scaling only after profit confirmation on strong trend days.
  - Small-capital mode disables aggressive scaling.
  - Averaging down is explicitly not allowed.

- `live_execution_safety_guard.py`
  - Adds duplicate/overlap protection and live-mode manual approval guidance.
  - Keeps PAPER/LIVE behavior separated by mode.

- `profit_opportunity_replay_engine.py`
  - Marks rejected near-miss setups for replay review.
  - Helps identify over-conservative rejections later.

- `adaptive_calibration_engine.py`
  - Safely suggests threshold calibration.
  - PAPER mode can simulate/apply with logging; LIVE mode remains advisory until evidence is sufficient.

- `dashboard_decision_explainer.py`
  - Builds plain-English “Why Trade / Why No Trade” summaries for dashboard and audit payloads.

## Pipeline integration

`TradeDecisionIntelligenceLayer.evaluate_candidate()` now includes:

1. Market regime check
2. MTF confirmation
3. Strategy suitability
4. Option premium risk
5. Premium quality
6. Capital-aware strategy selection
7. Orderflow/OI fusion
8. Risk approval
9. Entry timing
10. Trade quality scoring
11. Trend-day detection
12. Market memory
13. Lunch pullback/chop context
14. Trend continuation permission
15. Adaptive threshold
16. Trade follow-up
17. Position scaling policy
18. Live execution safety
19. Profit replay hint
20. Adaptive calibration hint
21. No-trade filter

## Small capital behavior

Default config now enables:

```yaml
capital:
  small_capital_mode: true
  small_capital_threshold: 75000
```

Small-capital mode automatically prefers:

- defined-risk only
- low quantity
- no naked selling
- no averaging down
- no revenge re-entry
- no high risk-to-capital trades
- no illiquid/wide-spread trades
- no expensive ATM buying without strong momentum

## Dashboard/audit visibility

Candidate score breakdown now includes:

- `capital_mode`
- `premium_quality_score`
- `followup_action`
- `market_memory`
- `scaling_policy`
- existing adaptive threshold/trend/lunch continuation fields

Decision intelligence now includes a `why_trade_why_no_trade` summary.

## Validation

- Python compile passed.
- Targeted tests passed: 13 passed.
