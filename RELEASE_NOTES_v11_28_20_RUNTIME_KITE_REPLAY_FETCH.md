# OptionEdge_AI v11.28.20 Runtime Kite Replay Fetch

This patch removes the manual historical CSV dependency from dashboard replay workflows.

## Fixed

- Backtest Replay Pro no longer tells the user to manually place a 1-minute CSV.
- Date-wise replay now attempts runtime Kite `historical_data` fetch when local candles are missing.
- Real Option Premium Replay now attempts runtime Kite option premium candle fetch when local option premium files are missing.
- Backtest and option replay download buttons now call dedicated runtime Kite fetch/download endpoints.

## Added

- `optionedge_ai/backtesting/kite_historical_data_fetcher.py`
  - fetches selected-symbol 1-minute index candles from Kite historical data
  - caches fetched data into `data/historical/{INSTRUMENT}_{YYYY-MM-DD}_1m.csv`
  - fetches selected-symbol option premium candles for nearest expiry / ATM strike window
  - caches fetched option premium data into `data/historical/options/{INSTRUMENT}_{YYYY-MM-DD}_option_premiums.csv`
  - creates fetch manifests for auditability

- Dashboard API endpoints:
  - `/api/backtest-source-data`
  - `/api/backtest-source-download`
  - `/api/option-replay-source-data`
  - `/api/option-replay-source-download`

## Important Reality Check

Kite historical data provides OHLC/volume and derivative OI, but it does not provide historical market depth or Greeks. When historical bid/ask is not available, the replay uses conservative estimated bid/ask from premium close. Greeks remain blank unless captured by the live runtime recorder.

## Config

Added under `dashboard_server`:

```yaml
dashboard_server:
  historical_data_dir: data/historical
  backtest_output_dir: data/reports/backtesting
  runtime_historical_fetch:
    enabled: true
    provider: KITE
    auto_fetch_missing_1m_candles: true
    auto_fetch_option_premiums: true
    cache_fetched_data: true
    option_strike_window: 2
```

## Validation

- Python compile passed
- Runtime Kite replay fetch tests passed
- Dashboard Telegram config tests passed
- Telegram SSL tests passed
