# OptionEdge_AI v11_28_136 Phase 0 - Source Map & Guardrails Completion Report

## Scope
Phase 0 created a non-behavior-changing source map and guardrail baseline for the remediation workflow.

## Files Added
- docs/remediation/PHASE_0_SOURCE_MAP_AND_GUARDRAILS.md
- tests/remediation/test_phase0_guardrails_static.py
- RELEASE_NOTES_v11_28_136_PHASE0_SOURCE_MAP_GUARDRAILS.md

## Verification Checklist
| Item | Status | Evidence |
|---|---|---|
| Source map report exists | COMPLETE | docs/remediation/PHASE_0_SOURCE_MAP_AND_GUARDRAILS.md |
| Guardrail tests added | COMPLETE | tests/remediation/test_phase0_guardrails_static.py |
| No trading behavior changed | COMPLETE | Only docs/tests/release notes added |
| launch.json preserved | COMPLETE | .vscode/launch.json unchanged and tested |
| Known runtime defects fixed | NOT DONE | Phase 0 intentionally does not fix runtime defects; Phase 1 starts actual fixes |
| Completion report created | COMPLETE | OptionEdge_AI_v11_28_136_Phase0_Source_Map_Guardrails_Completion_Report.md |

## Test Results
### python -m py_compile /mnt/data/phase0_patch_work/tests/remediation/test_phase0_guardrails_static.py
Return code: 0
### python -m pytest tests/remediation/test_phase0_guardrails_static.py -q
Return code: 0
```text
....                                                                     [100%]
4 passed in 0.14s
```

## Phase 0 Verdict
COMPLETE for preparation/guardrails. Runtime defects are intentionally not fixed in this phase and must be handled by Phase 1 onward.

## Next Detailed Task Prompt
```text
You are ChatGPT working as a senior-most production Python engineer, senior software architect, institutional NSE index-options trading-system architect, performance engineer, observability engineer, QA architect, and root-cause-first incident responder.

Project: OptionEdge_AI
Base source for this phase must be the latest successfully completed patch from the previous phase.

Mandatory behavior for every phase:
- Do not increase timeouts to hide the issue.
- Do not convert infrastructure failures into normal NO_TRADE.
- Do not mask failures with fallbacks, fake data, dummy rows, fake bid/ask, fake Greeks, or fake market data.
- LTP must never be used as fake bid/ask.
- PAPER and LIVE must preserve the same decision truth, scan health truth, broker truth, data truth, kill switch, and human override gates.
- Do not place real orders during tests.
- Reuse and extend existing modules/classes/functions before creating new modules.
- Preserve current dashboard table/grid readability and selected-symbol filtering.
- Preserve .vscode/launch.json additively. Do not overwrite or remove existing profiles. Preserve "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard" exactly.
- Keep YAML-based config. Do not require environment variables.
- Completion is invalid unless the phase completion verification pass checks every originally defined task against actual code/test/report evidence.
- The completion report must include COMPLETE / PARTIAL / NOT DONE / NOT VERIFIABLE status, evidence files/modules/tests, and honest limitations.
- After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
- When a phase is not complete, continue working on the same patch until the completion report proves closure; do not move to the next phase.
- Every phase must deliver a downloadable source patch ZIP and a separate downloadable completion report.

Start this phase only: Phase 1 - OptionEdge_AI v11_28_137 Unified Snapshot Truth + Static/Live Option Row Cache Root Fix.
Patch output name: OptionEdge_AI_v11_28_137_Unified_Snapshot_Truth_Cache_Root_Fix.zip.
Main goal: Fix snapshot_fetch hot path root cause by separating static option metadata from live quote overlay and adding child-stage telemetry.

Phase scope:
- Implement/extend OptionInstrumentIndexService.
- Implement/extend OptionStaticTemplateCache with stable key.
- Implement LiveQuoteOverlayBuilder.
- Remove spot-sensitive 3-second cache design from static option template path.
- Add snapshot child-stage timings.

Mandatory implementation details:
- Cache key must include symbol, trading_date, expiry, strike config, instrument_master_version, config_fingerprint.
- Do not cache live quote truth beyond current quote response.
- Log raw_option_rows_cache_hit, miss_reason, invalidation_reason, template_build_ms, live_overlay_ms, row_count.
- Add child timings for instrument_index, expiry_resolve, static_template_cache, quote_fetch, quote_parse, live_overlay, truth_build, mtf_fetch.
- Maintain NIFTY/BANKNIFTY scope and PAPER/LIVE common path.

Acceptance criteria:
- raw_option_rows_cache_hit becomes meaningful after first build in tests.
- Static template cache invalidates on trading day/instrument/config/expiry changes.
- No fake quote values introduced.
- Unit tests cover cache hit/miss/invalidation and live overlay correctness.
- Completion report compares expected runtime impact against baseline.

Required deliverables for this phase:
- Downloadable source patch ZIP named OptionEdge_AI_v11_28_137_Unified_Snapshot_Truth_Cache_Root_Fix.zip.
- Separate downloadable completion report named OptionEdge_AI_v11_28_137_Phase1_Completion_Report.md.
- Patch notes inside the ZIP and also as a separate report.
- Test results with passed/failed/not-verifiable status.
- Phase completion verification checklist with COMPLETE / PARTIAL / NOT DONE / NOT VERIFIABLE.
- Automatically provide the next detailed phase prompt at the end of the completion report.

After completing this phase, do not move to the next phase unless the completion report proves every acceptance criterion is complete or honestly not verifiable due to environment limits.
```