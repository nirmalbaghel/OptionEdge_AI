# OptionEdge_AI v11_28_138 - Phase 2 Completion Report

## Phase
Phase 2 - Executable Bid/Ask Depth Truth + Option-Chain Gate Hardening

## Base Source Used
`OptionEdge_AI_v11_28_137_Unified_Snapshot_Truth_Cache_Root_Fix_REVERIFIED.zip`

## Output Patch
`OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening.zip`

## Scope Statement
This phase implements the Phase 2 remediation objective from the institutional blueprint: executable bid/ask depth truth, row-level diagnostics, and tiered option-chain gate behavior. It intentionally does not implement Phase 3 decision/scan-health separation or Phase 4 post-decision bus work.

## Implementation Summary

### 1. Shared QuoteDepthParser
**Status:** COMPLETE

Implemented:
- `optionedge_ai/data/quote_depth_parser.py`
- `DepthParseResult`
- `QuoteDepthParser.parse()`

Behavior:
- Parses `depth.buy[0]` and `depth.sell[0]`.
- Returns explicit `OK`, `MISSING`, or `INVALID` status.
- Preserves `missing_reason` such as:
  - `QUOTE_MISSING`
  - `DEPTH_BUY_SELL_EMPTY`
  - `DEPTH_BUY_EMPTY`
  - `DEPTH_SELL_EMPTY`
  - `BEST_BID_PRICE_MISSING`
  - `BEST_ASK_PRICE_MISSING`
  - `BEST_ASK_BELOW_BID`
- Never substitutes LTP as bid or ask.

Evidence:
- `optionedge_ai/data/quote_depth_parser.py`
- `tests/remediation/test_phase2_executable_depth_truth.py`

### 2. LiveSnapshotProvider depth parsing replaced
**Status:** COMPLETE

Modified:
- `optionedge_ai/data/live_snapshot_provider.py`

The snapshot path now uses `QuoteDepthParser.parse()` inside `_build_live_quote_overlay()`.

Added row fields:
- `{side}_depth_status`
- `{side}_missing_depth_reason`
- `{side}_depth_buy_present`
- `{side}_depth_sell_present`
- `{side}_executable_spread`
- `{side}_spread_pct`

Safety rule preserved:
- LTP remains `ltp` only.
- Bid/ask remain missing/zero when executable depth is missing.
- No fake bid/ask is created.

Evidence:
- `optionedge_ai/data/live_snapshot_provider.py`
- `test_snapshot_path_uses_depth_parser_and_emits_row_metadata`

### 3. Tiered option-chain gate
**Status:** COMPLETE

Modified:
- `optionedge_ai/options_intelligence/live_option_chain_data_truth.py`

Extended `LiveOptionChainGateResult` with:
- `full_chain_health`
- `atm_band_health`
- `selected_leg_health`
- `missing_depth_row_count`
- `missing_depth_sample`
- `invalid_spread_count`
- `depth_status_by_side`
- `atm_band_missing_depth_count`
- `selected_leg_missing_depth_count`

Gate behavior:
- ATM-band executable depth remains mandatory and blocks execution when missing.
- Full-chain partial depth produces warning unless `option_chain.require_full_chain_depth` is enabled.
- Selected-leg health is exposed as `NOT_SELECTED_PRE_STRATEGY` placeholder for later strategy-leg binding.

Evidence:
- `LiveOptionChainDataTruthEngine._evaluate_gate()`
- `LiveOptionChainDataTruthEngine._depth_diagnostics()`
- `test_option_chain_gate_reports_tiered_depth_diagnostics_for_missing_depth`
- `test_option_chain_gate_accepts_full_depth_and_keeps_tier_fields`

### 4. Data-truth diagnostics
**Status:** COMPLETE

Added diagnostics in gate and summary:
- `missing_depth_row_count`
- `missing_depth_sample`
- `invalid_spread_count`
- `depth_status_by_side`
- `full_chain_health`
- `atm_band_health`
- `selected_leg_health`

Missing-depth sample includes:
- `tradingsymbol`
- `strike`
- `side`
- `instrument_token`
- `ltp_present`
- `depth_buy_present`
- `depth_sell_present`
- `quote_timestamp`
- `missing_reason`
- `depth_status`

Evidence:
- `LiveOptionChainDataTruthEngine._missing_depth_sample_row()`
- `test_option_chain_gate_reports_tiered_depth_diagnostics_for_missing_depth`

## Acceptance Criteria Verification

| Acceptance Criterion | Status | Evidence |
|---|---:|---|
| LTP present but bid/ask missing produces explicit bid/ask depth unsafe diagnostics | COMPLETE | `test_option_chain_gate_reports_tiered_depth_diagnostics_for_missing_depth`; fatal contains `DATA_UNSAFE_BID_ASK_DEPTH_MISSING` |
| Missing-depth sample contains tradingsymbol, strike, side, instrument_token, ltp_present, depth_buy_present, depth_sell_present, quote_timestamp, missing_reason | COMPLETE | Same test validates all required keys |
| Shared parser is used by snapshot path and ready for broker truth reuse | COMPLETE | `QuoteDepthParser` imported and used in `LiveSnapshotProvider._build_live_quote_overlay()` |
| Unit test: depth present | COMPLETE | `test_quote_depth_parser_depth_present` |
| Unit test: depth missing | COMPLETE | `test_quote_depth_parser_depth_missing_does_not_use_ltp_as_bid_ask` |
| Unit test: invalid spread | COMPLETE | `test_quote_depth_parser_invalid_spread` |
| Unit test: LTP not used as bid/ask | COMPLETE | `test_snapshot_path_uses_depth_parser_and_emits_row_metadata` |
| Option-chain gate distinguishes full-chain, ATM-band, selected-leg health | COMPLETE | `test_option_chain_gate_reports_tiered_depth_diagnostics_for_missing_depth`; `test_option_chain_gate_accepts_full_depth_and_keeps_tier_fields` |
| No fake bid/ask values introduced | COMPLETE | Parser and snapshot tests confirm missing depth remains missing/zero and not LTP |
| Dashboard/report-compatible fields added without breaking rendering | COMPLETE | Added additive fields only; existing row fields preserved |

## Tests Executed

```text
python -m py_compile optionedge_ai/data/quote_depth_parser.py optionedge_ai/data/live_snapshot_provider.py optionedge_ai/options_intelligence/live_option_chain_data_truth.py tests/remediation/test_phase2_executable_depth_truth.py
PASS

python -m pytest tests/remediation -q
14 passed in 1.46s
```

## Phase Completion Re-Verification

After implementation, the completion claims were checked against actual code and tests:

| Claim | Verification Result |
|---|---:|
| Shared parser exists | COMPLETE |
| Snapshot path uses shared parser | COMPLETE |
| Row-level depth metadata exists | COMPLETE |
| Tiered gate fields exist | COMPLETE |
| Missing-depth diagnostics include all required fields | COMPLETE |
| Full-chain vs ATM-band behavior exists | COMPLETE |
| No fake bid/ask from LTP | COMPLETE |
| Remediation tests pass | COMPLETE |

## Honest Limitations

- This phase does not yet wire the parser into every broker truth path. The shared parser is designed for reuse and the snapshot path is migrated. Broker truth centralization is part of later work.
- Selected-leg health is intentionally a pre-strategy placeholder: `NOT_SELECTED_PRE_STRATEGY`. The actual selected-leg binding belongs to the later strategy/decision phases after strategy candidate legs are known.
- Market-day live verification is not possible in this offline environment. Unit and static functional tests are complete for this phase.

## Final Phase 2 Verdict

**COMPLETE** against Phase 2 scoped acceptance criteria.

The patch should be used as the base for Phase 3.

---

# Next Phase Prompt - Phase 3

```text
You are ChatGPT working as a senior-most production Python engineer, senior software architect, institutional NSE index-options trading-system architect, Zerodha/Kite live-data integration expert, performance engineer, observability engineer, QA architect, and root-cause-first incident responder.

Project: OptionEdge_AI

Base source for this phase must be the latest successfully completed patch:
OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening.zip

Start this phase only:

Phase 3 - OptionEdge_AI v11_28_139
DecisionTruth vs ScanHealthTruth + Deadline-Aware Pipeline

Patch output name:
OptionEdge_AI_v11_28_139_DecisionTruth_ScanHealth_Deadline_Aware_Pipeline.zip

Mandatory behavior:
- Do not increase timeouts to hide the issue.
- Do not convert infrastructure failures into normal NO_TRADE.
- Do not mask failures with fallback/dummy/fake market data.
- PAPER and LIVE must preserve the same decision truth, scan health truth, broker truth, data truth, kill switch, and human override gates.
- Do not place real orders during tests.
- Reuse and extend existing modules/classes/functions before creating new modules.
- Preserve dashboard readability, selected-symbol filtering, YAML config, and .vscode/launch.json additively.
- Completion report must include COMPLETE / PARTIAL / NOT DONE / NOT VERIFIABLE checklist with evidence.
- After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
- When this phase is not complete, continue working on the same patch until the report proves closure; do not move to the next phase.
- Deliver a downloadable source patch ZIP and a separate downloadable completion report.

Main goal:
Separate immutable trading decision truth from scan/SLA health truth, add deadline-aware cancellation checks, and prevent late real decisions or watchdog events from overwriting the primary decision reason.

Phase scope:
1. Implement/extend DecisionTruth model.
2. Implement/extend ScanHealthTruth model.
3. Add ScanDeadlineContext.
4. Add deadline checks before heavy stages in DecisionPipeline and LiveSnapshotProvider where safe.
5. Update AppOrchestrator timeout handling so SCAN_TIMEOUT is infrastructure/scan health, not normal strategy NO_TRADE.
6. Ensure late decisions after timeout are audit-only and cannot emit normal user-facing decision alerts.
7. Fix BREACHED vs timeout_breached inconsistency with:
   - elapsed_breached
   - watchdog_triggered
   - timeout_breach_source
8. Ensure same decision ID can report:
   - DecisionTruth: DATA_UNSAFE_BID_ASK_DEPTH_MISSING
   - ScanHealthTruth: SLA_BREACHED
   without overwriting either truth.

Acceptance criteria:
- Watchdog cannot overwrite DecisionTruth.primary_reject_reason.
- SCAN_TIMEOUT is classified as infrastructure/scan-health issue, not normal market/strategy rejection.
- BREACHED and timeout_breached cannot contradict without explicit elapsed/watchdog source fields.
- Late worker decision after timeout is recorded as audit-only.
- Unit tests cover:
  1. DATA_UNSAFE + SLA_BREACHED coexistence
  2. synthetic timeout does not overwrite real decision reason
  3. elapsed breach without watchdog has correct source
  4. watchdog breach has correct source
  5. late decision audit-only behavior
- Completion report verifies every acceptance criterion with test names and files.

Required deliverables:
- Downloadable source patch ZIP named:
  OptionEdge_AI_v11_28_139_DecisionTruth_ScanHealth_Deadline_Aware_Pipeline.zip

- Separate downloadable completion report named:
  OptionEdge_AI_v11_28_139_Phase3_Completion_Report.md

- Patch notes inside ZIP and separate report.
- Test results.
- Phase completion verification checklist.
- Automatically provide the next detailed Phase 4 prompt at the end of the completion report.
```

---

## Post-Completion Reverification Addendum

A second verification was performed against the uploaded Word blueprint and uploaded text summary. One gap was found and fixed in the same Phase 2 patch:

- `MarketDataTruthEngine._broker_quote_check()` still had manual broker depth parsing.
- It now uses `QuoteDepthParser`.
- Broker execution truth no longer uses LTP as execution mid when bid/ask depth is missing.
- Added `test_market_data_truth_engine_uses_shared_depth_parser_and_does_not_use_ltp_as_mid()`.

Updated result:

```text
python -m pytest tests/remediation -q
15 passed in 1.39s
```

Final status: COMPLETE AFTER REVERIFICATION.
