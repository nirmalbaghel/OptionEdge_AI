# OptionEdge_AI v11.25 — Dashboard Fix Pack

This patch fixes the dashboard visibility and blank-card issues reported after the capital safety release.

## Fixed

- Capital page is now named exactly **Capital Safety** in the left navigation.
- `#capital` route opens the Capital Safety page.
- Command Center instrument status cards now read the correct `instrument` field from dashboard summary data.
- Market Prediction page no longer shows blank Simple Explanation / MTF / Key Reasons panels when persisted prediction rows are not available.
- Prediction page now builds a professional fallback summary from latest chart, decision, and candidate logs.
- Live Chart Cockpit now receives persisted broker/Kite MTF candles through `data/logs/candles/` after scan cycles.
- Dashboard empty-state messages are now specific and professional.

## Important

Broker-style candlestick rendering requires real OHLC candles. The system now logs Kite MTF candles after each scan cycle, but the chart will stay empty until the pipeline receives real candle data from Kite and writes it to dashboard logs.
