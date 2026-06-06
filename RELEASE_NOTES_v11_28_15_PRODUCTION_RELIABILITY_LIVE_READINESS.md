# OptionEdge_AI v11.28.15 - Production Reliability & Live Readiness Layer

Base patch: `OptionEdge_AI_v11_28_14_institutional_dashboard_command_center.zip`.

## Added
- Replay-grade data reliability layer: 1m/3m/5m/15m/30m candle autosave, option premium autosave, option-chain snapshots, OI/IV/Greeks snapshots, stale/missing/duplicate detection, websocket recovery and broker desync detection.
- Real option premium backtest v2: selected strike premium replay, bid/ask simulation, slippage, brokerage/charges, partial fill simulation, option liquidity scoring and realistic entry/exit prices.
- Live execution hardening: pending/not-filled order handling, partial fill handling, rejected order handling, broker timeout recovery, broker reconciliation gate, auto square-off guard, emergency kill switch, daily loss lock and API failure lock.
- Trade lifecycle intelligence: pre-entry check, entry confirmation, post-entry monitoring, partial profit, trailing SL, reversal warning, exit classification and post-trade review hooks.
- Small-capital growth mode v3: no naked selling, no averaging, no revenge re-entry, no high-premium buying without momentum, no trade if one loss can damage capital, max 1-2 high-quality trades/day.
- Controlled learning: paper-mode simulation, live-mode suggestions only, user approval required for live parameter changes.
- Simple trader dashboard view for non-technical users.
- Strategy quality ranking and Telegram daily report builder.
- Production health/versioning layer with feature flags and health checks.

## Dashboard
New pages added with downloadable page JSON and included in Excel report:
- Simple Trader View
- Real Data Reliability
- Real Option Premium Replay
- Live Execution Hardening
- Trade Lifecycle Intelligence
- Controlled Learning
- Strategy Quality Ranking
- Telegram Daily Report
- Production Health & Packaging

## Safety
No feature forces live trades. Live mode remains protected by broker/data/kill-switch/reconciliation checks.
