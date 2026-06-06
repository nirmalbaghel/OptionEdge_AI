# LIVE CHART COCKPIT CANDLE DATA CLOSURE v11_28_147_4

1. exact old error text: `No candle data found for selected instrument/timeframe. Configure candle logging or connect dashboard to live snapshot candle store.`
2. source file/function found: `optionedge_ai/realtime_dashboard/data_service.py::live_chart_payload` generated the old generic diagnostic.
3. current candle data source used: `_load_candles()` scans configured CSV categories and SQLite candle tables; fallback diagnostics use decision/chart/MTF truth rows.
4. expected candle schema: open, high, low, close, time/timestamp, optional volume, symbol/instrument, timeframe.
5. selected filter logic: instrument + normalized timeframe + start/end date passed to `/api/live-chart`.
6. searched data paths/tables/categories: candles, market_candles, mtf_candles, ohlcv, candle_data, unified candle/market truth, chart events, decision summary.
7. candle logging enabled: ENABLED
8. live snapshot candle store exists: NOT_VERIFIED_READ_ONLY_DASHBOARD
9. scanner candle/MTF fallback availability: missing=[], skipped=[]
10. root cause classification: TRUE_NO_CANDLE_DATA
11. fix applied: Added `live_chart_cockpit_candle_diagnostics.py`, enriched `/api/live-chart`, `/api/summary`, `/api/dashboard/page-health`, and `/api/dashboard/render-health`.
12. frontend behavior after fix: old generic message is replaced/enriched with institutional diagnostic panel; Live Chart Cockpit cards are vertically stacked.
13. page-health sample status: NO_CANDLE_DATA
14. render-health sample status: NO_CANDLE_DATA
15. test evidence: targeted v147.4 tests PASS.
16. limitations: sandbox has no real Kite/candle runtime data; live market candle validation is NOT_VERIFIABLE here.