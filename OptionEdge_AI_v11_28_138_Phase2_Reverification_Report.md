# OptionEdge_AI v11_28_138 - Phase 2 Reverification Report

## Phase
Phase 2 - Executable Bid/Ask Depth Truth + Option-Chain Gate Hardening

## Reverification Purpose
This report re-checks the Phase 2 completion report against:

1. Actual patch code.
2. Actual remediation tests.
3. Uploaded Word remediation blueprint.
4. Uploaded text error summary.

The purpose is to confirm whether the Phase 2 claims are truly complete and to fix any Phase 2 gap before moving to Phase 3.

## Base Patch Reverified
`OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening.zip`

## Reverified Output Patch
`OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening_REVERIFIED.zip`

---

## 1. Reverification Against Phase 2 Completion Report

| Phase 2 Claim | Actual Evidence | Status |
|---|---|---:|
| Shared QuoteDepthParser exists | `optionedge_ai/data/quote_depth_parser.py` with `DepthParseResult` and `QuoteDepthParser.parse()` | COMPLETE |
| Snapshot path uses shared parser | `LiveSnapshotProvider._build_live_quote_overlay()` calls `QuoteDepthParser.parse()` | COMPLETE |
| Row-level depth metadata exists | `ce/pe_depth_status`, `missing_depth_reason`, `depth_buy_present`, `depth_sell_present`, `executable_spread`, `spread_pct` are emitted | COMPLETE |
| No LTP-as-bid/ask fallback | Missing depth leaves bid/ask at 0/missing and never copies LTP into bid/ask | COMPLETE |
| Option-chain gate distinguishes health tiers | `LiveOptionChainGateResult` includes `full_chain_health`, `atm_band_health`, `selected_leg_health` | COMPLETE |
| Missing-depth diagnostics include required fields | `_missing_depth_sample_row()` emits tradingsymbol, strike, side, instrument_token, ltp_present, depth flags, quote timestamp, missing reason | COMPLETE |
| Full-chain partial depth is warning unless configured | `_evaluate_gate()` blocks ATM-band depth, optionally blocks full chain when `option_chain.require_full_chain_depth=True` | COMPLETE |
| Unit tests pass | `python -m pytest tests/remediation -q` -> 15 passed | COMPLETE |

---

## 2. Reverification Against Uploaded Word Blueprint and Text Summary

| Blueprint/Text Requirement | Phase 2 Coverage | Status |
|---|---|---:|
| Executable bid/ask depth truth gap must be fixed with row-level diagnostics | Shared parser + snapshot metadata + gate diagnostics implemented | COMPLETE |
| Never fake bid/ask from LTP | Snapshot and broker execution truth tests verify LTP is not used as bid/ask or execution mid | COMPLETE |
| Missing depth sample must include exact row context | Gate sample includes tradingsymbol/strike/side/token/ltp/depth flags/timestamp/reason | COMPLETE |
| All-or-nothing option-chain gate must become tiered | full_chain_health / atm_band_health / selected_leg_health added | COMPLETE |
| Full-chain missing depth should not blindly block when selected/ATM band is valid unless configured | implemented via `option_chain.require_full_chain_depth` | COMPLETE |
| Duplicate depth parsing across modules should be removed | Initial Phase 2 had a gap: `MarketDataTruthEngine._broker_quote_check()` still parsed depth manually. This is now fixed. | COMPLETE AFTER FIX |
| Shared parser should be reusable across snapshot, broker truth, execution truth, dashboard/report truth | Snapshot and broker execution quote path now both use `QuoteDepthParser`; diagnostics are dashboard/report-compatible additive fields | COMPLETE |
| Data truth diagnostics should include missing_depth_row_count, missing_depth_sample, invalid_spread_count, depth_status_by_side | Gate and summary include these fields | COMPLETE |
| Broker/execution quote truth must not use LTP as fallback when bid/ask missing | Corrective fix sets execution mid to 0 when depth missing and emits BROKER_BID_ASK_INVALID with parser reason | COMPLETE AFTER FIX |

---

## 3. Gap Found During Reverification

### Gap
The original Phase 2 completion report said the parser was ready for broker truth reuse, but the uploaded blueprint/text required duplicate depth parsing across modules to be removed. Actual code showed:

`optionedge_ai/data_truth/market_data_truth_engine.py::_broker_quote_check()` still parsed `depth.buy` / `depth.sell` manually.

### Risk
This could create inconsistent missing-depth classification between snapshot truth and broker execution truth. It also allowed execution `mid` to fall back to LTP when bid/ask was missing, which violated the principle that LTP must never become fake executable pricing.

### Fix Applied in Same Phase
Modified:

`optionedge_ai/data_truth/market_data_truth_engine.py`

Changes:
- Imported and used `QuoteDepthParser` in `_broker_quote_check()`.
- Removed manual broker depth parsing.
- Broker quote invalid-depth reason now includes parser status/reason.
- Execution leg diagnostics now include:
  - `depth_status`
  - `missing_depth_reason`
  - `depth_buy_present`
  - `depth_sell_present`
  - `executable_spread`
  - `spread_pct`
- Execution mid price is now `0.0` when depth is not executable; it no longer falls back to LTP.

Added test:

`test_market_data_truth_engine_uses_shared_depth_parser_and_does_not_use_ltp_as_mid()`

---

## 4. Static Code Evidence

Confirmed only the shared parser reads raw `quote["depth"]` directly:

```text
optionedge_ai/data/quote_depth_parser.py
```

No remaining direct `depth.buy/depth.sell` parsing was found in `optionedge_ai/` after the corrective fix.

---

## 5. Tests Executed

```text
python -m py_compile optionedge_ai/data/quote_depth_parser.py optionedge_ai/data/live_snapshot_provider.py optionedge_ai/options_intelligence/live_option_chain_data_truth.py optionedge_ai/data_truth/market_data_truth_engine.py tests/remediation/test_phase2_executable_depth_truth.py
PASS

python -m pytest tests/remediation -q
15 passed in 1.39s
```

---

## 6. Final Reverification Checklist

| Item | Status | Evidence |
|---|---:|---|
| Completion report claims checked against actual code | COMPLETE | This report |
| Completion report checked against uploaded Word blueprint | COMPLETE | Requirement mapping table above |
| Completion report checked against uploaded text summary | COMPLETE | Requirement mapping table above |
| Missing implementation point identified | COMPLETE | Broker truth path duplicate parser found |
| Same Phase 2 patch corrected before moving ahead | COMPLETE | `MarketDataTruthEngine` fix applied |
| Re-tests executed after fix | COMPLETE | 15 passed |
| Updated reverified patch generated | COMPLETE | `OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening_REVERIFIED.zip` |

---

## Final Verdict

**Phase 2 is COMPLETE after reverification and same-phase corrective fix.**

The reverified Phase 2 patch should be used as the base for Phase 3.

---

# Next Phase Prompt - Phase 3

```text
You are ChatGPT working as a senior-most production Python engineer, senior software architect, institutional NSE index-options trading-system architect, Zerodha/Kite live-data integration expert, performance engineer, observability engineer, QA architect, and root-cause-first incident responder.

Project: OptionEdge_AI

Base source for this phase must be the latest successfully completed patch:
OptionEdge_AI_v11_28_138_Executable_Depth_Truth_Option_Chain_Gate_Hardening_REVERIFIED.zip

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
- Completion report must be rechecked against actual code/tests and the uploaded remediation documents before moving to the next phase.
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
- Completion report is reverified against actual code/tests and uploaded remediation documents before final delivery.

Required deliverables:
- Downloadable source patch ZIP named:
  OptionEdge_AI_v11_28_139_DecisionTruth_ScanHealth_Deadline_Aware_Pipeline.zip

- Separate downloadable completion report named:
  OptionEdge_AI_v11_28_139_Phase3_Completion_Report.md

- Patch notes inside ZIP and separate report.
- Test results.
- Phase completion verification checklist.
- Automatic next detailed Phase 4 prompt at the end of the completion report.
```
