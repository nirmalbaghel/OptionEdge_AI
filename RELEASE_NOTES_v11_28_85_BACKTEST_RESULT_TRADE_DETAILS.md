# OptionEdge_AI v11.28.85 - Backtest Result & Trade Details UX

Base: v11.28.84 Kite CSV Backtest Input Contract

## Fixes

- Added a visible **Run Date Backtest** button inside the Date Backtest input toolbar so users do not miss the action.
- Added common-user first result panels to Date Backtest and Backtest Replay Pro.
- Added complete trade details table for simulated trades:
  - strategy
  - direction
  - planned expiry
  - long/short legs
  - strikes
  - entry time / exit time
  - entry index price / exit index price
  - index points
  - estimated option points
  - quantity
  - gross P&L
  - costs
  - net P&L
  - result
  - exit reason
  - exact/proxy P&L mode
- Keeps honest data mode: index CSV gives proxy option decision/P&L unless historical option premium candles exist.
- Exact option leg prices are displayed only when historical option premium replay data is available.

## Design intent

A common user should first see: trade taken or not, which strategy, where entry/exit happened, how many points were captured/lost, and what the P&L result was. Detailed module cards remain below for audit/root-cause analysis.
