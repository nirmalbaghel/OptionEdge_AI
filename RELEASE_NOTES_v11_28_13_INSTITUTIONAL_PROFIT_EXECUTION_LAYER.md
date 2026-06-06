# OptionEdge_AI v11.28.13 - Institutional Profit Execution Layer

Added advanced modules for:

- Real option premium backtest with bid/ask, OI, IV, Greeks, slippage and brokerage support.
- Historical market data collector for spot candles, option candles, option-chain snapshots, decisions, rejected setups and executions.
- Trade follow-up compatibility with stronger setup memory hooks.
- Advanced exit intelligence: partial booking, trailing stop, VWAP/structure break, premium decay and time-based exits.
- Small Capital Profit Mode v2: defined-risk only, low quantity, no naked selling, no averaging, no revenge re-entry and risk-to-capital enforcement.
- Telegram trade preview engine with optional chart preview image before YES/NO approval.
- Live execution safety v2: daily loss lock, loss-streak lock, duplicate/same-symbol lock, max open positions, auto square-off and broker-status readiness.
- Performance analytics API for win rate, average profit/loss, profit factor, max drawdown, best/worst strategy, rejection reasons and missed opportunities.
- Controlled adaptive learning/calibration layer: paper simulation allowed; live remains advisory/user-approved.
- Strategy playbook engine that picks best strategy families for bullish, bearish, sideways, high-risk, low-liquidity and small-capital conditions.

Safety stance: this patch makes the system more dynamic, but does not loosen live trading safety blindly.
