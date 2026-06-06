# OptionEdge_AI v11.26 — Professional Dashboard Stability & Excel Reports

## Fixed
- Fixed dashboard runtime error: `cards.map is not a function`.
- Market Prediction cards now safely handle list, dict, JSON string, or missing payload formats.
- Dashboard table rendering is now defensive against unexpected object/string payloads.
- Command Center NIFTY/BANKNIFTY status now reads both `instrument` and `name` fields.
- Top toolbar actions now work after frontend errors are prevented.

## Dashboard UX
- Replaced basic toolbar buttons with a more professional control bar:
  - Capital Safety
  - Compact View
  - Refresh Data
  - HTML Report
  - Export Excel Report
- Updated dashboard title/footer to v11.26.
- Improved empty candle message for broker OHLC candle availability.

## Excel Reporting
- Added `/api/dashboard-report` endpoint.
- The report downloads as `.xlsx` and includes sheet-wise dashboard data:
  - Overview
  - Command Center
  - Market Prediction
  - Capital Rejections
  - Capital Events
  - Live Chart Candles
  - Live Chart Decisions
  - Open Positions
  - Trades
  - Trade Legs
  - Executions
  - Rejections
  - Risk Controls
  - Alerts
  - Telegram Delivery
  - Scanner Events
  - Indicator Signals
  - Decision Fusion
  - Backtesting
  - Charts Summary

## Technical
- Added `optionedge_ai/realtime_dashboard/excel_report.py`.
- XLSX generation uses Python standard library only; no extra package is required.
- Python compile validation passed.
