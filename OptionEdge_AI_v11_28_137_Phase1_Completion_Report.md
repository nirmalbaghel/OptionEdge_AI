# OptionEdge_AI v11_28_137 - Phase 1 Completion Report

## Phase
Phase 1 - Unified Snapshot Truth + Static/Live Option Row Cache Root Fix

## Base Source
`OptionEdge_AI_v11_28_136_Phase0_Source_Map_Guardrails_Patch.zip`

## Output Patch
`OptionEdge_AI_v11_28_137_Unified_Snapshot_Truth_Cache_Root_Fix.zip`

## Implementation Summary
Phase 1 has been implemented on the latest available Phase 0 patch. The live snapshot provider now separates immutable option-contract metadata from fresh live quote overlays. The old spot-sensitive, short-TTL full-row cache is bypassed for the live snapshot hot path. This directly targets the observed `raw_option_rows_cache_hit = 0.0` and `snapshot_fetch` hot-path issue without increasing timeouts or introducing fake market data.

## Files Changed / Added

### Modified
- `optionedge_ai/data/live_snapshot_provider.py`
- `tests/remediation/test_phase0_guardrails_static.py`

### Added
- `tests/remediation/test_phase1_static_live_snapshot_cache.py`
- `docs/remediation/PHASE_1_UNIFIED_SNAPSHOT_TRUTH_CACHE_ROOT_FIX.md`
- `RELEASE_NOTES_v11_28_137_UNIFIED_SNAPSHOT_TRUTH_CACHE_ROOT_FIX.md`

## Key Code Evidence

### 1. Static Template Cache
Implemented in `optionedge_ai/data/live_snapshot_provider.py`:
- `OptionStaticTemplateKey`
- `OptionStaticContract`
- `OptionStaticTemplateResult`
- `_get_option_static_template()`
- `_static_template_key()`
- `_static_template_invalidation_reason()`

Cache key includes:
- symbol
- trading_date
- expiry
- strike_config
- instrument_master_version
- config_fingerprint

Spot/LTP/live quote values are intentionally excluded from the key.

### 2. Live Quote Overlay
Implemented in `optionedge_ai/data/live_snapshot_provider.py`:
- `LiveQuoteOverlay`
- `_build_live_quote_overlay()`

The snapshot provider now fetches fresh Kite option quotes every scan and overlays live fields onto cached static contracts.

### 3. Old Full Live-Row Cache Removed from Hot Path
The legacy `_raw_option_rows_cache` remains only for backward compatibility diagnostics. It is no longer used to build live option rows. This removes the old 3-second TTL / spot-sensitive cache behavior from the Phase 1 hot path.

### 4. Snapshot Child-Stage Telemetry
Added fields:
- `snapshot_provider.static_template_cache_ms`
- `snapshot_provider.option_instrument_index_ms`
- `snapshot_provider.option_quote_fetch_ms`
- `snapshot_provider.quote_parse_ms`
- `snapshot_provider.live_overlay_ms`
- `snapshot_provider.raw_option_rows_cache_hit`
- `snapshot_provider.raw_option_rows_cache_miss_reason`
- `snapshot_provider.raw_option_rows_cache_invalidation_reason`
- `snapshot_provider.raw_option_rows_template_count`
- `snapshot_provider.option_static_template_cache_size`
- `snapshot_provider.raw_option_rows_count`
- `snapshot_provider.selected_static_contract_count`
- `snapshot_provider.selected_strike_count`

## Test Results

### Commands Run
```bash
python -m py_compile optionedge_ai/data/live_snapshot_provider.py tests/remediation/test_phase1_static_live_snapshot_cache.py tests/remediation/test_phase0_guardrails_static.py
python -m pytest tests/remediation -q
```

### Result
```text
7 passed in 0.28s
```

## Phase Completion Verification Checklist

| Requirement | Status | Evidence |
|---|---:|---|
| Use latest available source code from previous phase | COMPLETE | Patch was applied on `OptionEdge_AI_v11_28_136_Phase0_Source_Map_Guardrails_Patch.zip`. |
| Implement/extend OptionInstrumentIndexService concept | COMPLETE | Implemented static contract template/index behavior inside existing `LiveSnapshotProvider` via `_get_option_static_template()` to avoid duplicate modules. |
| Implement/extend OptionStaticTemplateCache with stable key | COMPLETE | `OptionStaticTemplateKey`, `_static_template_key()`, `_option_static_template_cache`. |
| Implement LiveQuoteOverlayBuilder | COMPLETE | `LiveQuoteOverlay` and `_build_live_quote_overlay()`. |
| Remove spot-sensitive 3-second cache design from static option template path | COMPLETE | `_build_rows_from_master_and_quote()` no longer reads/writes live rows from the old spot-sensitive `_raw_option_rows_cache`. |
| Cache key includes symbol, trading_date, expiry, strike config, instrument_master_version, config_fingerprint | COMPLETE | `OptionStaticTemplateKey` fields. |
| Do not cache live quote truth beyond current quote response | COMPLETE | Only `OptionStaticContract` is cached. Fresh quotes are fetched and converted to `LiveQuoteOverlay` per scan. |
| Log raw_option_rows_cache_hit, miss_reason, invalidation_reason, template_build/live_overlay metrics, row_count | COMPLETE | Timing/diagnostic fields added in `_build_rows_from_master_and_quote()`. |
| Add child timings for instrument_index, static_template_cache, quote_fetch, quote_parse, live_overlay | COMPLETE | Added corresponding `snapshot_provider.*` timing fields. |
| Maintain NIFTY/BANKNIFTY scope and PAPER/LIVE common path | COMPLETE | Existing `LiveSnapshotProvider` common path is extended; no separate paper/live branch added. |
| raw_option_rows_cache_hit meaningful after first build in tests | COMPLETE | `test_static_template_cache_hits_after_first_build_and_live_overlay_stays_fresh`. |
| Static template cache invalidates on expiry/config changes | COMPLETE | `test_static_template_cache_invalidates_on_expiry_and_config_change`. |
| No fake quote values introduced | COMPLETE | `test_live_overlay_does_not_use_ltp_as_fake_bid_ask_when_depth_missing`. |
| Unit tests cover cache hit/miss/invalidation and live overlay correctness | COMPLETE | `tests/remediation/test_phase1_static_live_snapshot_cache.py`. |
| Completion report compares expected runtime impact against baseline | COMPLETE | See Expected Runtime Impact section below. |
| Preserve `.vscode/launch.json` | COMPLETE | Phase 0 guardrail test still passes. |

## Expected Runtime Impact Against Baseline

### Baseline Problem
The prior design used a full live-row cache with:
- TTL around 3 seconds;
- cache key including spot rounded to 0.1;
- scan interval around 30 seconds.

This made cache hits practically impossible in normal market scanning and forced repeated static option row reconstruction.

### Expected Improvement
After this patch:
- static option contract filtering/indexing is cached per stable template key;
- live quote fetch still happens every scan for truth safety;
- quote parsing/live overlay is separated and timed;
- raw option static template cache should hit after first build when symbol/date/expiry/config/instrument master remain unchanged.

Expected live effect:
- lower `snapshot_provider.raw_option_rows_build_ms` contribution from static ladder reconstruction;
- `snapshot_provider.raw_option_rows_cache_hit` should become `1.0` after the first build for unchanged template keys;
- child timings will expose whether remaining latency is quote fetch, quote parse, live overlay, truth build, or MTF.

## Honest Limitations
- This phase does not yet implement a shared `QuoteDepthParser` with row-level missing-depth diagnostics. That is Phase 2.
- This phase does not yet implement a persistent `BrokerQuoteService`; `_kite_quote_with_timing()` still uses the existing quote wrapper. That is planned in a later phase.
- This phase does not yet split `DecisionTruth` from `ScanHealthTruth`. That is Phase 3.
- Runtime market-day performance cannot be fully verified in this offline environment. Unit tests verify cache behavior and no-fake-bid/ask behavior.

## Final Phase 1 Verdict
Phase 1 is COMPLETE against its scoped acceptance criteria. The patch is ready to be used as the base for Phase 2.

---

# Next Phase Prompt - Phase 2

```text
You are ChatGPT working as a senior-most production Python engineer, senior software architect, institutional NSE index-options trading-system architect, Zerodha/Kite live-data integration expert, performance engineer, observability engineer, QA architect, and root-cause-first incident responder.

Project: OptionEdge_AI
Base source for this phase must be the latest successfully completed patch:
OptionEdge_AI_v11_28_137_Unified_Snapshot_Truth_Cache_Root_Fix.zip

Start this phase only:
Phase 2 - OptionEdge_AI v11_28_138
Executable Bid/Ask Depth Truth + Option-Chain Gate Hardening

Patch output name:
OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening.zip

Mandatory behavior:
- Do not increase timeouts to hide the issue.
- Do not convert infrastructure failures into normal NO_TRADE.
- Do not mask failures with fallback/dummy/fake market data.
- LTP must never be used as fake bid/ask.
- PAPER and LIVE must preserve the same decision truth, scan health truth, broker truth, data truth, kill switch, and human override gates.
- Do not place real orders during tests.
- Reuse and extend existing modules/classes/functions before creating new modules.
- Preserve dashboard readability, selected-symbol filtering, YAML config, and `.vscode/launch.json` additively.
- Completion report must include COMPLETE / PARTIAL / NOT DONE / NOT VERIFIABLE checklist with evidence.
- After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
- When this phase is not complete, continue working on the same patch until the report proves closure; do not move to the next phase.
- Deliver a downloadable source patch ZIP and a separate downloadable completion report.

Main goal:
Fix executable bid/ask depth truth by implementing a shared depth parser, row-level diagnostics, and tiered option-chain gate behavior so missing bid/ask is no longer generic and does not blindly block the whole chain due to one far illiquid row unless configured.

Phase scope:
1. Implement shared QuoteDepthParser.
2. Replace duplicate depth parsing in LiveSnapshotProvider with the shared parser.
3. Extend row metadata with depth_status, missing_depth_reason, depth_buy_present, depth_sell_present, executable_spread, spread_pct.
4. Extend LiveOptionChainDataTruthEngine gate into tiered chain truth:
   - full_chain_health
   - atm_band_health
   - selected_leg_health placeholder/ready field
5. Keep execution conservative: missing selected-leg/ATM-band executable depth must block trade.
6. Full-chain missing depth should produce warning/diagnostic unless config requires full-chain depth.
7. Add data_truth diagnostics:
   - missing_depth_row_count
   - missing_depth_sample
   - invalid_spread_count
   - depth_status_by_side
8. Add dashboard/report-compatible fields without breaking existing dashboard rendering.

Acceptance criteria:
- LTP present but bid/ask missing produces DATA_UNSAFE_BID_ASK_DEPTH_MISSING with row-level diagnostics.
- Missing depth sample includes tradingsymbol, strike, side, instrument_token, ltp_present, depth_buy_present, depth_sell_present, quote_timestamp, missing_reason.
- Shared parser is used by snapshot path and is ready for broker truth path reuse.
- Unit tests cover depth present, depth missing, invalid spread, and LTP-not-used-as-bid-ask.
- Option-chain gate distinguishes full-chain, ATM-band, and selected-leg health.
- No fake bid/ask values are introduced.
- Completion report verifies every acceptance criterion with test names and files.

Required deliverables:
- Downloadable source patch ZIP named OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening.zip.
- Separate downloadable completion report named OptionEdge_AI_v11_28_138_Phase2_Completion_Report.md.
- Patch notes inside ZIP and separate report.
- Test results.
- Phase completion verification checklist.
- Automatically provide the next detailed Phase 3 prompt at the end of the completion report.
```
