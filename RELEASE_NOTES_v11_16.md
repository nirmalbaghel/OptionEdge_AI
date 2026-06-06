# OptionEdge_AI v11.16 — Dashboard Data Binding & Analysis UX Fix

This patch focuses on dashboard correctness and usability after v11.15.

## Fixed

- Global symbol/date/mode filters now apply consistently across CSV, JSONL, SQLite, position state and alert metadata.
- Dashboard reads both folder-style logs (`data/logs/decision_summary/*.csv`) and flat logs (`data/logs/decision_summary_YYYY-MM-DD.csv`).
- Rejections page now uses decision-summary rejection records instead of staying blank.
- Intelligence Lab now has fallback analytics from chart intelligence, chart events, decision summary and risk logs when specialized scanner/indicator/fusion logs are not emitted yet.
- Risk & Safety now shows risk-control details derived from risk, risk-reward, decision and live-readiness logs.
- Alerts page now includes Telegram delivery monitor parsed from `alert_audit.delivery_results_json`.
- Trade Detail page added: select/click any trade_id/decision_id/alert_id and see chronological history across decisions, candidates, RR, risk, execution, alerts, chart events and lifecycle logs.
- Live Chart Cockpit no longer looks silently blank when candle logs are missing; it shows diagnostics and chart-intelligence context. Real candlestick rendering still requires OHLC candle logging/live candle store.
- Trades & Executions page includes no-execution reasons so the execution section is useful even when trades are rejected.

## Notes

- Candlestick chart cannot draw real candles unless OHLC candle data is logged under supported stores (`candles`, `market_candles`, `mtf_candles`, `ohlcv`) or SQLite tables with the same names.
- Telegram failures are now visible in the dashboard. If the error is SSL/certificate related, fix local Python/Windows certificate/proxy/network trust before expecting Telegram delivery.
- `.vscode/launch.json` includes the required `OptionEdge_AI - Refresh Zerodha Instruments` debug profile.
