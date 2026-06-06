# OptionEdge_AI v11.28.75 - Dashboard Fast Symbol Refresh + Market Scan Timing Clarity

## Root fixes
- Disabled external-context refresh from dashboard symbol/page refresh by default. Dashboard reads must stay local/read-only during market time.
- Disabled external-context refresh inside every per-symbol trading cycle by default. Context refresh belongs to startup/background jobs, not the hot market scan path.
- Added short in-memory dashboard payload cache to avoid re-reading the same dashboard payload repeatedly during quick UI interactions.
- Added browser AbortController protection so changing symbol quickly cancels stale `/api/summary` requests instead of waiting for old NIFTY/BANKNIFTY requests to finish and render late.
- Added immediate selected-symbol loading feedback in the dashboard when the symbol is changed.

## Important timing note
- `runtime.scan_interval_seconds` is the planned sleep after a full cycle completes. In the shared config it remains 30 seconds.
- Processing delay after `CYCLE_STARTED` should be minimized; planned cycle interval is separate from scan processing time.
- For 1-minute timeframe trading, 30-second scan interval is acceptable for observation, but candle-close strategies should still use candle-close gating.

## Config changes
```yaml
auto_context_update:
  run_before_cycle: false
  run_on_dashboard_refresh: false

dashboard_server:
  payload_cache_ttl_seconds: 1.0
```
