# OptionEdge_AI v11.28.9 - Date-wise Backtest Replay

Adds a dashboard-ready date-wise replay/backtest facility.

## Added

- `optionedge_ai/backtesting/datewise_replay_service.py`
- Dashboard API: `/api/date-backtest?instrument=NIFTY&date=YYYY-MM-DD`
- Dashboard page: **Date-wise Backtest Replay**
- Local historical candle loader from `data/historical/{INSTRUMENT}_{YYYY-MM-DD}_1m.csv`
- 1m to 3m/5m/15m/30m MTF resampling
- Trend-day classification
- Small-capital defined-risk strategy replay
- Proxy P&L with lot size, delta approximation, trailing stop and cost estimate
- Clear NO_INTRADAY_DATA response when candles are missing

## Important limitation

This patch does not fabricate data. If no 1-minute historical candle CSV is present, it will not claim a backtest. Index-only data gives proxy P&L only. Exact option P&L needs historical option candles / chain snapshots.
