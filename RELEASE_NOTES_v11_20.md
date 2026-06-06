# OptionEdge_AI v11.20 — Market Prediction Intelligence

This release adds a full advisory Market Prediction Intelligence layer for options trading decision support.

## Added

- `optionedge_ai/market_prediction/` package
  - Next candle probabilistic forecast
  - Multi-timeframe alignment builder
  - Breakout probability
  - Fakeout / trap risk
  - Reversal risk
  - Trend continuation probability
  - Range-bound / sideways risk
  - Volatility expansion probability
  - Option premium decay and premium momentum context
  - Entry quality grade: A / B / C / AVOID
  - Exit / profit-booking risk
  - Stop-loss survival warning
  - Trade failure risk
  - No-trade zone risk
  - Dashboard-friendly plain-English cards
  - Outcome tracker foundation for future calibration

## Integrated

- Decision pipeline now generates `market_prediction` after chart/professional context is built.
- Strategy scorecard now consumes prediction context as a controlled advisory factor.
- App orchestrator logs `market_prediction` and `prediction_risk` rows.
- Realtime dashboard data service loads prediction records and exposes prediction overview KPIs.
- Browser dashboard now has a separate `Market Prediction` page.

## Safety Rule

The prediction layer is advisory only. It does not place orders and does not bypass:

- Strategy Engine
- Risk Engine
- Execution Engine
- Position Guard
- Duplicate Trade Guard
- Capital Protection

## Dashboard UX

The new page explains signals in simple language for non-traders:

- Market Bias
- Next Candle Outlook
- Is Trade Allowed?
- Fakeout / trap risk
- Option premium risk
- Entry quality
- Exit warning
- No-trade zone
