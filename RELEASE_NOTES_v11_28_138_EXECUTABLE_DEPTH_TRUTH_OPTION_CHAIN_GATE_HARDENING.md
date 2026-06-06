# OptionEdge_AI v11_28_138 - Executable Depth Truth + Option-Chain Gate Hardening

## Phase
Phase 2 - Executable Bid/Ask Depth Truth + Option-Chain Gate Hardening

## Base
OptionEdge_AI_v11_28_137_Unified_Snapshot_Truth_Cache_Root_Fix_REVERIFIED.zip

## Summary
This patch hardens executable option-chain truth by replacing inline bid/ask depth extraction with a shared `QuoteDepthParser`, adding row-level missing-depth diagnostics, and extending the live option-chain truth gate with tiered health fields for full-chain, ATM-band, and selected-leg readiness.

## Key Changes
- Added `optionedge_ai/data/quote_depth_parser.py`.
- Extended `LiveSnapshotProvider` live overlay rows with:
  - `depth_status`
  - `missing_depth_reason`
  - `depth_buy_present`
  - `depth_sell_present`
  - `executable_spread`
  - `spread_pct`
- Replaced direct inline depth parsing in snapshot path with shared parser.
- Extended `LiveOptionChainDataTruthEngine` gate diagnostics:
  - `full_chain_health`
  - `atm_band_health`
  - `selected_leg_health`
  - `missing_depth_row_count`
  - `missing_depth_sample`
  - `invalid_spread_count`
  - `depth_status_by_side`
- Added tests for depth-present, depth-missing, invalid spread, no LTP-as-bid/ask, and tiered option-chain gate behavior.

## Safety Notes
- No timeout threshold was increased.
- No fake bid/ask was introduced.
- LTP remains separate and is never substituted for bid/ask.
- No real order path was modified or exercised.
- PAPER/LIVE common data-truth path remains shared.

## Tests
```text
python -m py_compile optionedge_ai/data/quote_depth_parser.py optionedge_ai/data/live_snapshot_provider.py optionedge_ai/options_intelligence/live_option_chain_data_truth.py tests/remediation/test_phase2_executable_depth_truth.py
python -m pytest tests/remediation -q
14 passed in 1.46s
```
