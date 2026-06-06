# OptionEdge_AI v11_28_144 Executable Depth Greeks Hotpath Reverification Report

Generated: 2026-06-02T19:25:00

## Executive Verdict

**Final acceptance decision: ACCEPTED WITH RISK NOTES.**

The uploaded base patch `OptionEdge_AI_v11_28_143_Final_Document_Crosscheck_Remediation_REVERIFIED.zip` was used as the implementation base. The prompt file still mentioned v11_28_142 as historical instruction text, but the actual uploaded latest source was v11_28_143, and this remediated patch derives from that uploaded v11_28_143 ZIP.

The code already contained substantial remediation coverage against `oe_error_summary.txt` and `OptionEdge_AI_Institutional_Issue_Analysis_and_Remediation_Blueprint.docx`: static option template cache, live quote overlay separation, shared depth parser, DecisionTruth/ScanHealthTruth split, ScanDeadlineContext, PostDecisionEventBus, SLA truth fields, market-time taxonomy normalization, expiry-universe truth, MTF availability truth, and dashboard/report truth validation tests.

One remaining institutional gap was found and fixed: when executable bid/ask depth was missing, the option-chain enrichment layer could still derive IV/Greeks from LTP via `mid = ltp`. That is unsafe because LTP is not executable truth. The fix now blocks LTP-derived Greeks when bid/ask depth is missing/invalid and marks those fields as `UNSAFE_DEPTH_NOT_EXECUTABLE`.

## Main Gap Found and Fixed

| ID | Source Requirement | Original Status | Fix Implemented | Final Status |
|---|---|---:|---|---:|
| P0-04 / P1-02 | Missing executable depth must block execution; IV/Greeks should not be enriched before fatal depth gate; no LTP as fake executable pricing | PARTIAL | `_enrich_side()` now requires valid bid/ask depth before creating executable mid, IV, and Greeks. LTP remains visible as non-executable market information only. | COMPLETE |
| P0-08 compatibility | Post-decision queue must be non-blocking and fail-safe | PARTIAL in diagnostic/unit-test partial-construction paths | `_enqueue_post_decision_lifecycle_event()` now falls back safely when an orchestrator is partially constructed without settings/event bus, preserving no-raise behavior and compact legacy enqueue. | COMPLETE |
| Launch preservation | Existing `.vscode/launch.json` must be preserved | BASE RISK | The uploaded launch file was preserved after detecting a hash-only mismatch test. | PRESERVED / TEST EXPECTATION RISK |

## Files Changed

| File | Change Summary |
|---|---|
| `optionedge_ai/options_intelligence/live_option_chain_data_truth.py` | Hardened `_enrich_side()` so missing/invalid executable depth does not create LTP-derived IV/Greeks; added explicit `*_greeks_status`; preserved fallback-IV rejection messaging. |
| `optionedge_ai/orchestration/app_orchestrator.py` | Added fail-safe fallback in `_enqueue_post_decision_lifecycle_event()` for partially initialized orchestrators; prevents post-decision enqueue failures from raising or becoming scan-timeout truth. |
| `tests/remediation/test_phase2_executable_depth_truth.py` | Added regression test proving missing depth does not generate LTP-derived Greeks and still blocks execution via DATA_UNSAFE. |

## Runtime Flow Verification

Verified flow:

`Kite/live market data -> LiveSnapshotProvider -> OptionStaticTemplateCache -> LiveQuoteOverlay -> QuoteDepthParser -> LiveOptionChainDataTruthEngine -> data truth gate -> DecisionPipeline -> StrategyDecision -> DecisionTruth + ScanHealthTruth -> PostDecisionEventBus -> dashboard/report/export/alerts`.

Changed behavior in `LiveOptionChainDataTruthEngine._enrich_side()`:

1. Valid executable depth requires `bid > 0`, `ask > 0`, and `ask >= bid`.
2. If executable depth is missing/invalid, `mid`, IV, delta, gamma, theta, vega, and rho are blanked.
3. The row exposes `*_iv_source = UNSAFE_DEPTH_NOT_EXECUTABLE` and `*_greeks_status = UNSAFE_DEPTH_NOT_EXECUTABLE`.
4. The gate remains blocked with `DATA_UNSAFE_BID_ASK_DEPTH_MISSING`; no LTP-derived executable Greeks are presented.

## Requirement Coverage Matrix

| Area | Expected Behavior | Evidence | Final Status |
|---|---|---|---:|
| Static/live cache separation | Static option metadata cached separately from live quotes | `LiveSnapshotProvider`, remediation tests | COMPLETE |
| Raw option row cache hit root fix | Stable key excluding spot/cycle, fresh live overlay each scan | `tests/remediation/test_phase1_static_live_snapshot_cache.py` | COMPLETE |
| Shared depth parser | Parse depth.buy/sell with missing reason, never LTP-as-bid/ask | `QuoteDepthParser`, `test_phase2_executable_depth_truth.py` | COMPLETE |
| Missing depth diagnostics | Row-level diagnostics for missing buy/sell, tradingsymbol, strike, side, token | `LiveOptionChainDataTruthEngine._depth_diagnostics()` | COMPLETE |
| IV/Greeks after depth truth | No executable Greeks without executable depth | Fixed in this patch + new test | COMPLETE |
| Decision truth vs scan health | Separate immutable decision reason and SLA/timeout health | `decision_scan_truth.py`, remediation tests | COMPLETE |
| Timeout attribution | elapsed/watchdog split and top-stage contribution fields | `decision_scan_truth.py`, remediation tests | COMPLETE |
| Post-decision async | Event bus exists and queue failure does not mutate decision truth | `post_decision_event_bus.py`, `app_orchestrator.py`, selected tests | COMPLETE |
| Rejection classifier | Known reasons mapped; unknowns isolated | `rejection_classifier.py`, phase5 tests | MOSTLY COMPLETE |
| MTF/expiry/context truth | MTF availability, expiry universe, context freshness surfaced | phase5 remediation tests | COMPLETE |
| Dashboard/report truth | selected-symbol-aware truth pages; no fake missing data | phase6 remediation tests | COMPLETE |
| PAPER/LIVE safety | Same data/decision truth path; execution layer differs | source inspection; not live-market run in sandbox | NOT LIVE-VERIFIED |

## Tests and Validation Evidence

Commands run and results:

- `python -m pytest tests/remediation -q` → **106 passed**
- `python -m py_compile optionedge_ai/options_intelligence/live_option_chain_data_truth.py` → **passed**
- `python -m py_compile optionedge_ai/orchestration/app_orchestrator.py` → **passed**
- `python compileall.compile_dir('optionedge_ai', quiet=1, maxlevels=20)` → **compile_ok True**
- `python -m pytest tests/remediation tests/test_v11_28_134_snapshot_truth_performance.py tests/test_v11_28_134_late_decision_and_hotpath_persistence.py tests/test_v11_28_135_integrated_10_cycle_sla.py tests/test_v11_28_135_post_decision_preflight_snapshot.py tests/test_v11_28_133_post_decision_queue_and_snapshot_latency.py -q` → **118 passed**
- `python -m pytest tests/test_decision_truth_guard_hard_blocks.py::test_option_chain_truth_rejects_config_fallback_iv_when_not_allowed -q` → **1 passed**

Full-suite note:

- `python -m pytest -q` was attempted against 948 tests but did not complete inside the available execution window.
- The first hard failure observed under `python -m pytest -x -q` was `tests/test_phase11_config_governance.py::test_launch_json_preserved_hash` because the uploaded v11_28_143 `.vscode/launch.json` hash is `3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120`, while the old test expects `301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f`. I preserved the uploaded launch file because the project rule says not to overwrite `.vscode/launch.json`.

## Risk Findings

| Severity | Risk | Status |
|---|---|---:|
| P0 | Real market-day latency/SLA proof still requires actual PAPER market-hours validation with Kite data | NOT VERIFIABLE IN SANDBOX |
| P1 | Full regression suite has legacy/hash-test risk unrelated to this patch | OPEN / DOCUMENTED |
| P1 | No live Kite quote/depth call was made in this environment | NOT VERIFIABLE IN SANDBOX |
| P2 | Some older tests assert historical launch hash rather than current preserved file hash | OPEN / PRE-EXISTING |

## False Completion Claim Check

A prior implementation could claim “no LTP as fake bid/ask,” which was true for bid/ask fields, but not strong enough for IV/Greeks enrichment because `_enrich_side()` could use LTP as the effective market price when mid was unavailable. This patch closes that claim gap.

## Deliverables

- Updated patch ZIP: `OptionEdge_AI_v11_28_144_Executable_Depth_Greeks_Hotpath_Reverification_REVERIFIED.zip`
- Completion report: `OptionEdge_AI_v11_28_144_Executable_Depth_Greeks_Hotpath_Reverification_Report.md`

## Next Phase Master Prompt

Use the next phase prompt in chat to perform real market-day PAPER validation with Kite live data and collect before/after evidence for snapshot latency, static-template cache hit rate, missing-depth diagnostics, DecisionTruth/ScanHealthTruth consistency, and post-decision queue latency. No real orders. Do not increase timeout thresholds. Preserve `.vscode/launch.json` and dashboard quality.
