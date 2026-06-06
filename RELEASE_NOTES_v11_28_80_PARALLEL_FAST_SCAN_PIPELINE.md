# OptionEdge_AI v11.28.80 — Parallel Fast Scan Pipeline

Base patch used: **v11.28.79_market_scan_watchdog_root_diagnostics**.

## Purpose
Market scans must not spend minutes between `SYMBOL_SCAN_STARTED` and completion. This patch implements a staged, SLA-controlled, symbol-isolated fast scan pipeline without removing Unified Truth or weakening decision/risk/execution gates.

## Root fixes
- Runs configured symbols such as NIFTY and BANKNIFTY in parallel using isolated symbol tasks.
- Keeps per-symbol data truth, strategy, risk and execution gates ordered inside each symbol pipeline.
- Adds cycle-level SLA completion diagnostics.
- Keeps timeout diagnostics as root-cause events, not as hidden normal no-trade.
- Uses smart ATM strike window for market-time option quote requests: default ATM ±4 strikes.
- Fixes Kite timestamp parsing to use market-local time base and prioritizes Kite `timestamp` as the primary quote freshness field.
- Keeps `last_trade_time` diagnostic only; it is not used as quote freshness.
- Avoids generic 999999 feed-stale masking when exact row-level quote diagnostics are available.

## Important config
```yaml
runtime:
  parallel_symbol_scan_enabled: true
  parallel_symbol_scan_workers: 2
  console_scan_verbosity: slow_only
  print_symbol_scan_started: false
  print_symbol_scan_completed: true
  max_symbol_scan_seconds: 8
  warn_symbol_scan_seconds: 2
  max_cycle_scan_seconds: 20
  enforce_symbol_scan_timeout: true

option_chain:
  strikes_around_atm: 4
  max_strikes_around_atm: 8
  strike_window: 4
```

## Validation performed
- `python -m compileall -q optionedge_ai` — PASS
- YAML parse smoke test — PASS
- Focused tests: `pytest -q tests/test_patch80_parallel_fast_scan.py` — 4 passed
- `--refresh-instruments` blank-credential fast-path smoke test — PASS

## Safety notes
- This patch does not place real orders during tests.
- Unified Truth remains enabled.
- Decision-critical gates remain synchronous and ordered per symbol.
- Timeout result is a diagnostic fail-closed protection; the blocking active stage must still be fixed if it appears.
