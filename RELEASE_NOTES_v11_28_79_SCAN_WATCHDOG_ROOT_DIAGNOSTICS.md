# OptionEdge_AI v11_28_79 - Market Scan Watchdog + Root Diagnostics

Base: v11_28_78.

## Purpose
Prevent a single symbol scan from blocking the whole market scanner while exposing the exact root-cause stage. This is not a fallback-first fix; timeout events are explicit diagnostic failures that must be root-caused from `active_stage_on_timeout`, `LIVE_SNAPSHOT_STAGE_*` logs, and stage timings.

## Changes
- Added hard per-symbol scan watchdog controlled by `runtime.enforce_symbol_scan_timeout`.
- Added explicit `SCAN_TIMEOUT` decision when a symbol exceeds `runtime.max_symbol_scan_seconds`.
- Added active-stage diagnostics for slow/hung scans.
- Added strict Kite quote timeout wrapper controlled by `runtime.enforce_kite_quote_timeout` and `broker.quote_timeout_seconds`.
- Added live snapshot stage progress logs for index/option quote fetches.
- Preserved 30-second planned scan interval; watchdog prevents 5-minute hangs.

## New/updated config
```yaml
broker:
  quote_timeout_seconds: 2
runtime:
  enforce_symbol_scan_timeout: true
  enforce_kite_quote_timeout: true
  print_live_snapshot_stage_progress: true
```

## Validation
- `python -m compileall -q optionedge_ai` passed.
- Mocked symbol timeout watchdog test passed.
- Mocked Kite quote timeout test passed.
