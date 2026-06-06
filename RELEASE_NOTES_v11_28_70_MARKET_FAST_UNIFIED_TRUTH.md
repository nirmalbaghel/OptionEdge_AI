# OptionEdge_AI v11.28.70 - Market-Fast Unified Truth Refactor

## Purpose
Keep the Unified Truth layer active without blocking live market scans.

## Key fixes
- Decision-critical truth stamping remains synchronous in the trading path.
- Heavy central-publish mirror rows are moved to a background queue writer.
- Transaction and idempotency ledgers now use buffered persistence instead of rewriting JSON on every normal log event.
- Order/execution/recovery-critical transaction phases still force persistence for safety.
- Continuous mode now prints `CYCLE_STARTED` immediately before each market scan so the console no longer appears frozen while a scan is running.
- Dashboard top toolbar now shows selected-symbol ticker, for example: `NIFTY 50 23879.60 -27.55 (-0.12%)`, when live runtime logs contain price/change fields.

## Important safety design
This patch does not remove Unified Truth. It separates:

- **Synchronous path:** fields needed for decision safety, idempotency, transaction status, freshness, identity and hard gates.
- **Background path:** report/audit mirror CSV fan-out and non-blocking central publish visibility rows.

## Config added
```yaml
unified_truth:
  market_fast_mode: true
  mirror_enabled: true
  mirror_write_mode: background
  mirror_queue_maxsize: 20000
  mirror_flush_batch_size: 250
  mirror_flush_interval_seconds: 2
  transaction_atomicity:
    enabled: true
    fail_closed: true
    persist_mode: buffered
    flush_every_records: 100
  idempotency:
    persist_mode: buffered
    flush_every_records: 100
    dedupe_window_seconds: 900
```
