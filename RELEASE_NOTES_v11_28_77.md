# OptionEdge_AI v11.28.77 - Live Snapshot SLA Root Diagnostics + Non-Blocking Alerts

Base patch used: **v11_28_76_market_scan_sla_timeouts**.

## Root fixes

1. Added live snapshot stage timings so slow market scans can be traced to exact stages instead of being hidden behind `NO_TRADE`.
   - index quote timing
   - option quote batch timing
   - option-chain build timing
   - unified option truth build timing
   - data quality gate timing
   - total snapshot timing

2. Added stale option quote row diagnostics.
   - exact strike
   - CE/PE side
   - tradingsymbol
   - instrument token
   - quote timestamp/source
   - quote_received_at
   - exchange_timestamp
   - last_trade_time
   - quote_missing flag and reason

3. Fixed missing Kite quote handling.
   - If Kite does not return a symbol in the quote response, the row is not silently marked fresh using local now time.
   - Missing quote response is explicitly diagnosed as `KITE_QUOTE_RESPONSE_MISSING_FOR_SYMBOL`.

4. Made Telegram delivery non-blocking for non-critical alerts.
   - Console/logging remains available.
   - WARNING/NO_TRADE alerts are queued asynchronously and no longer block the market scan path.
   - Critical/FATAL configured categories remain synchronous.

5. Extended `SYMBOL_SCAN_COMPLETED` output.
   - includes `sla_status`
   - includes `stage_timings_ms`
   - includes stale quote diagnostic sample

## Config additions

```yaml
notifications:
  telegram:
    timeout_seconds: 2
    async_delivery_enabled: true
    async_non_critical_only: true
    async_queue_maxsize: 500
    force_sync_categories:
      - ORDER_EXECUTED
      - TRADE_ENTERED
      - TRADE_EXITED
      - SL_HIT
      - TARGET_HIT
      - LIVE_ORDER_REJECTED
      - BROKER_DESYNC_FATAL
      - KILL_SWITCH_TRIGGERED
      - POSITION_MISMATCH
      - PROTECTION_MISSING
      - SUPERVISOR
      - LIVE_READINESS
```

## Test status

- `python -m compileall optionedge_ai` passed.
- Focused mocked regression passed:
  - old `last_trade_time` + fresh Kite REST received_at does not create false stale quote.
  - missing Kite quote response is diagnosed, not hidden.
  - async Telegram WARNING alert returns immediately and does not block scan.

No real broker orders were placed.
