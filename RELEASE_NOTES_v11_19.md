# OptionEdge_AI v11.19 — Dashboard After-Hours Persistence

## Fixed

- Trading scans/execution still stop after market close.
- Browser dashboard now remains active after trading scans stop when running with `--with-dashboard` from VS Code Debug/Run.
- If the market is already closed when the app starts, the dashboard stays available for analysis instead of the Python process exiting immediately.
- Added idle heartbeat output so the console clearly shows that only the dashboard is alive and trading scans are stopped.

## Config

```yaml
runtime:
  allow_dashboard_after_hours: true
  keep_dashboard_alive_after_market_close: true
  dashboard_idle_heartbeat_seconds: 60
```

## Behavior

- `--dashboard-server` already runs independently and remains active.
- `--with-dashboard` now keeps the process alive after `MARKET_CLOSED` / `market_close_time reached` so VS Code Debug does not shut the dashboard down.
- Press Ctrl+C / Stop Debugging to shut down the dashboard.
