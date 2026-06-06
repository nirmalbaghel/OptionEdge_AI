# OptionEdge_AI v11.28.83 - Date Backtest + Backtest Replay Pro Production Rebuild

Base: `v11_28_82_async_decision_log_writer_participant_oi_recovery`

## Scope
This patch rebuilds the Date Backtest and Backtest Replay Pro dashboard pages to match their intended definitions:

- Date Backtest = selected-date historical decision validation.
- Backtest Replay Pro = intraday candle/event replay with decision debugging and audit evidence.

## Key Changes

### Date Backtest
- Adds dedicated symbol/date/expiry/mode/strategy controls.
- Shows selected-date final verdict: TRADE / NO_TRADE / WAIT / proxy-only decision.
- Shows day context, market regime, direction, OHLC, change points and data source.
- Shows module/risk gate result including MTF, strategy suitability, option premium/OI/Greeks/liquidity readiness and lifecycle result.
- Shows entry/exit possibility and simulated P&L where historical data supports it.
- Shows honest data availability; missing historical option-chain data is never fabricated.
- Shows audit report rows for UAT/production review.

### Backtest Replay Pro
- Adds separate API endpoint `/api/backtest-replay-pro`.
- No longer redirects to Date Backtest.
- Shows replay summary cards, data readiness and replay controls.
- Adds candle-by-candle/event checkpoint timeline.
- Adds module-wise gate timeline.
- Adds entry/exit lifecycle replay.
- Adds missed-trade/rejection root-cause analysis.
- Adds audit report evidence.

### Backend
- Extends `DatewiseReplayBacktestService` with audit-ready payloads:
  - `decision_verdict`
  - `data_availability`
  - `gate_summary`
  - `replay_timeline`
  - `module_gate_timeline`
  - `entry_exit_lifecycle`
  - `missed_trade_analysis`
  - `audit_report`
- Adds `run_replay_pro()` for Backtest Replay Pro.
- Adds dashboard service/server endpoint for Backtest Replay Pro.

## Safety / Truth Rules
- Historical option premium and option-chain data are not invented.
- If exact option data is unavailable, the page clearly marks the mode as index-proxy / data-required.
- Backtest/replay remains historical-only and does not place orders.

## Validation
- `python -m compileall -q optionedge_ai` passed.
- `pytest -q tests/test_patch83_backtest_replay_pages.py` passed.
