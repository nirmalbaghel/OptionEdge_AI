# OptionEdge_AI v11.28.74 - Kite Quote Timestamp Root Fix

## Purpose
Fix false DATA_UNSAFE stale-feed/stale-option-row blocks caused by treating Kite `last_trade_time` as quote freshness.

## Root Cause
For NSE options, `last_trade_time` is the time of the last actual trade, not the freshness time of the current broker quote/depth snapshot. Illiquid or quiet strikes can have an old `last_trade_time` while the Kite REST quote response and bid/ask depth were received now. Previous logic used `timestamp or last_trade_time`, which could mark valid quote rows stale.

## Fixes
- Added trusted quote timestamp normalization in `LiveSnapshotProvider`.
- Quote freshness now prefers: `exchange_timestamp`, `timestamp`, `last_price_timestamp`, `last_tick_at`, then exact Kite REST `received_at` time.
- `last_trade_time` is now stored as trade recency only and is not used for quote freshness by default.
- Added per-leg audit fields:
  - `ce/pe_quote_timestamp_source`
  - `ce/pe_quote_received_at`
  - `ce/pe_exchange_timestamp`
  - `ce/pe_last_trade_age_seconds`
  - `ce/pe_quote_freshness_source`
- Updated live option-chain truth, selected-leg quality, and broker execution quote truth to use quote/depth snapshot freshness instead of last-trade recency.
- Added config flag `data.allow_last_trade_time_as_quote_timestamp: false` for explicit diagnostic override only.

## Safety
This does not fake market data. It distinguishes broker quote snapshot freshness from last traded time and preserves last-trade age separately for diagnostics. Trade approval remains blocked if quote/depth snapshot freshness cannot be proven.
