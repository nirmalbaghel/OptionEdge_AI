# OptionEdge_AI v11_28_137 - Phase 1 Unified Snapshot Truth + Static/Live Option Row Cache Root Fix

## Objective
Fix the Phase 1 P0 snapshot hot-path root cause by separating immutable option-contract metadata from live quote truth. The previous raw option row cache used a short TTL and a spot-sensitive key, causing raw_option_rows_cache_hit to remain ineffective in normal 30-second scan intervals.

## Implemented Changes

### 1. Static Template Cache
Implemented `OptionStaticTemplateKey`, `OptionStaticContract`, and `OptionStaticTemplateResult` in `optionedge_ai/data/live_snapshot_provider.py`.

The stable cache key includes:
- symbol
- trading_date
- expiry
- strike_config
- instrument_master_version
- config_fingerprint

The key intentionally excludes spot/LTP/live quote fields.

### 2. Static/Live Separation
The snapshot provider now caches only static option contract metadata and fetches fresh Kite quotes every scan. Live quote fields are converted into `LiveQuoteOverlay` instances and overlaid onto cached static contracts.

### 3. Removed Hot-Path Dependence on Spot-Sensitive 3-Second Full-Row Cache
The legacy `_raw_option_rows_cache` is retained only for backward compatibility diagnostics but is no longer used for the live snapshot construction path.

### 4. Child Stage Telemetry
Added snapshot timing/diagnostic fields:
- `snapshot_provider.static_template_cache_ms`
- `snapshot_provider.option_instrument_index_ms`
- `snapshot_provider.option_quote_fetch_ms`
- `snapshot_provider.quote_parse_ms`
- `snapshot_provider.live_overlay_ms`
- `snapshot_provider.raw_option_rows_cache_hit`
- `snapshot_provider.raw_option_rows_cache_miss_reason`
- `snapshot_provider.raw_option_rows_cache_invalidation_reason`
- `snapshot_provider.raw_option_rows_template_count`
- `snapshot_provider.selected_static_contract_count`
- `snapshot_provider.selected_strike_count`
- `snapshot_provider.raw_option_rows_count`

### 5. Tests
Added `tests/remediation/test_phase1_static_live_snapshot_cache.py` covering:
- first build cache miss and second build cache hit;
- fresh live quote overlay after static cache hit;
- invalidation on expiry/config changes;
- LTP is not used as fake bid/ask when depth is missing.

Updated Phase 0 guardrail test to reflect Phase 1 replacement of the old cache-smell baseline.

## Expected Runtime Impact
The heavy option contract filtering and template construction now happens once per stable symbol/date/expiry/config/instrument-version key, not once per symbol scan. Live quote fetch still occurs every scan to preserve real market truth.

## Scope Boundary
This phase does not yet implement:
- full QuoteDepthParser row-level missing-depth diagnostics;
- BrokerQuoteService persistent executor;
- DecisionTruth vs ScanHealthTruth split;
- PostDecisionEventBus.

Those are planned in later phases.
