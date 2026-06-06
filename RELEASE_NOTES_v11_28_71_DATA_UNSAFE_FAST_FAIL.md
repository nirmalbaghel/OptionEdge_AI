# OptionEdge_AI v11.28.71 - Data Unsafe Fast-Fail + Symbol Scan Visibility

## Purpose
This patch fixes the live-market delay observed after `CYCLE_STARTED` where the system could spend minutes inside the first symbol scan even when the live data truth guard would eventually reject the cycle.

## Root Cause
The decision pipeline fetched a live snapshot and detected unsafe data, but still continued through heavy downstream layers before applying the pre-strategy truth guard:
- option-chain analysis
- full Greeks surface construction
- external event scan
- volatility intelligence
- chart intelligence
- professional context
- market prediction
- AI shadow evaluation

This wasted market time and could emit misleading chart-pattern Telegram alerts even though the feed was already unsafe/unavailable/stale.

## Fix
- Added immediate data-unsafe fast-fail immediately after `LiveSnapshotProvider.get_snapshot()` and `DataQualityChecker.assert_approved()`.
- If Kite client/feed/option-chain truth is unsafe, the pipeline now returns `NO_TRADE` immediately.
- Heavy analysis layers are skipped until live data truth is safe.
- Added per-symbol console visibility:
  - `SYMBOL_SCAN_STARTED`
  - `SYMBOL_SCAN_COMPLETED`
  - elapsed seconds
  - primary rejection reason

## Safety
Unified Truth is preserved. The patch does not weaken risk gates. It makes the strict truth guard earlier and faster.

## Expected Output
After `CYCLE_STARTED`, the console should now show each symbol immediately:

```json
{
  "status": "SYMBOL_SCAN_STARTED",
  "instrument": "NIFTY"
}
```

If data is unsafe, completion should happen quickly:

```json
{
  "status": "SYMBOL_SCAN_COMPLETED",
  "instrument": "NIFTY",
  "decision_status": "NO_TRADE",
  "primary_reject_reason": "DATA_UNSAFE: ..."
}
```
