# OptionEdge_AI v11.28.76 - Market Scan SLA + Broker API Timeout Hardening

## Purpose
Prevent market-time scans from appearing stuck for minutes between cycles. The planned scan interval may remain 30 seconds, but an individual broker quote/historical request and per-symbol scan must surface timing diagnostics quickly.

## Changes
- Added `broker.api_timeout_seconds: 2` and passed it to `KiteConnect(timeout=...)`.
- Added runtime scan SLA settings:
  - `runtime.warn_symbol_scan_seconds: 2`
  - `runtime.max_symbol_scan_seconds: 8`
  - `runtime.max_cycle_scan_seconds: 20`
- `SYMBOL_SCAN_STARTED` now prints SLA thresholds.
- `SYMBOL_SCAN_COMPLETED` now prints `sla_status` as `OK`, `SLOW`, or `BREACHED`.
- Slow/breached scans are recorded in `scan_performance` logs for root-cause tracing.

## Safety
- Does not remove Unified Truth.
- Does not convert unsafe data into tradable data.
- Does not change the configured 30-second planned scan interval.
- Focuses on eliminating broker/network blocking and making the exact slow symbol visible.
