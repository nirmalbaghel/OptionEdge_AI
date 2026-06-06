# OptionEdge_AI v11_28_93 Hard Dry-Run Audit Report

## Executive summary

I audited the uploaded `OptionEdge_AI_v11_28_93` source tree as an institutional-grade hard dry-run, using the acceptance contract as the governing standard: no fake or dummy data, no hidden fallback masking, no broker or historical fetch from dashboard paths, common PAPER/LIVE intelligence where applicable, replay no-lookahead, symbol-wise NIFTY/BANKNIFTY truth, and YAML-style threshold governance. Those requirements are explicit in the specification, and the earlier implementation reports state that Zone/OI/Flow intelligence is intended to feed the common `TradeDecisionIntelligenceLayer` and dashboard/report/replay surfaces rather than a parallel path. fileciteturn0file10 fileciteturn0file11

The repository was already in strong shape from a test-regression standpoint, but the deep audit still surfaced two non-trivial defects that were not being caught by the existing suite. First, dashboard replay rows were **timestamp-safe but state-unsafe**: they showed `no_lookahead_source_time == candle_time`, yet the actual Zone/OI/Confluence state stamped into each replay row came from a single final snapshot, which could leak future-state knowledge backward across earlier candles. Second, some user-facing dashboard assets still **claimed runtime option-premium broker-history fetch behavior**, while the hardened backend had already disabled that path. Those were not “red test” failures, but they were real architectural and safety defects, so I fixed them rather than leaving them hidden.

After the fixes, the codebase compiled successfully, targeted safety and replay contracts passed, and the full repository test suite passed at **604/604**. No new parallel decision path was introduced, `.vscode/launch.json` remained byte-identical, and the dashboard safety posture became stricter than before. The final dry-run verdict is **PAPER_UAT_PARTIAL_WITH_DATA_SOURCE_LIMITATION**: the codebase is now strong for offline hard-dry-run and regression purposes, but final real-market PAPER readiness still depends on market-day published truth rows such as candles, option-chain/OI, IV/Greeks, India VIX, and max-pain where published. That distinction is also consistent with the spec’s insistence on exposing data-dependent limitations honestly instead of masking them. fileciteturn0file10

## Scope and method

The audit covered five areas in the exact order an institutional software-architect review should cover them.

The first area was **build and regression integrity**. I ran `compileall`, targeted acceptance/safety/replay suites, and then full repository `pytest`. The second area was **static code safety**, with a focused scan of `optionedge_ai/realtime_dashboard` for direct broker-order, Telegram-send, and dashboard historical-fetch tokens. The third area was **decision-path tracing**, following the code from Zone/OI/Flow intelligence into `FlowZoneConfluenceEngine`, then into `TradeDecisionIntelligenceLayer`, and from there into exit-plan enrichment. The fourth area was **dashboard/export/replay contract validation**, including symbol filtering, dummy-value detection, and no-lookahead replay data. The fifth area was **performance smoke testing**, separating live decision-path cost from heavier dashboard/replay payload cost.

The acceptance contract itself matters here because it explicitly requires no fake data, no hidden `NO_TRADE` masking, common PAPER/LIVE decision intelligence where applicable, and replay that does not repaint or use future candles. The implementation reports also describe the intended dashboard and decision integration footprint that this audit had to verify rather than assume. fileciteturn0file10 fileciteturn0file11

The key commands and their final results were as follows:

| Command | Result |
|---|---:|
| `python -m compileall -q optionedge_ai tests` | PASS |
| `PYTHONPATH=. pytest -q tests/test_final_hardening_dashboard_safety.py tests/replay/test_zone_oi_replay_incremental_state.py tests/replay/test_zone_oi_flow_final_no_lookahead_acceptance.py tests/replay/test_zone_oi_replay_decision_history.py tests/dashboard/test_zone_oi_flow_field_contract_completeness.py` | 13 passed |
| `PYTHONPATH=. pytest -q tests/intelligence/test_zone_oi_flow_acceptance_auditor.py tests/intelligence/test_zone_oi_flow_uat_readiness.py tests/dashboard/test_zone_oi_flow_field_contract_completeness.py tests/replay/test_zone_oi_flow_final_no_lookahead_acceptance.py tests/safety/test_zone_oi_flow_safety_contract.py` | 14 passed |
| `PYTHONPATH=. pytest -q` | 604 passed |

The full-repository result is especially important. It means the fixes were integrated without breaking the existing decision, dashboard, replay, or hardening baseline.

## Findings and fixes applied

Two findings mattered enough to justify source changes.

### Replay no-lookahead defect

The most important defect was in `optionedge_ai/realtime_dashboard/zone_oi_flow_intelligence.py`. The replay payload builder was creating one final Zone/OI/Context/Confluence result and then copying that final state across every replay row, only changing the timestamp. In plain terms, the **timestamp field looked non-repainting, but the intelligence state could still be future-informed**.

That problem was architectural, not cosmetic. A replay row is only trustworthy if both of these are true:

1. the source timestamp is not from the future, and  
2. the state shown for that candle is computed only from rows available up to that candle.

Before the fix, rule one was satisfied, but rule two was not.

I corrected this by refactoring the dashboard builder so that replay rows are now generated through incremental prefix recomputation. The new flow inside `ZoneOIFlowDashboardBuilder` is:

- `_row_time(...)`
- `_rows_upto_time(...)`
- `_replay_state_at(...)`
- `_build_replay_rows(...)`

Now, for each replay candle, the builder recomputes Zone/OI/Context/Order-Flow/Trap/Premium/Expiry/Advanced/Confluence state using only the candles and published rows available **up to that candle time**. This closes the future-state leakage that the earlier implementation allowed.

### Dashboard safety-message drift

The second defect was a safety-governance drift across user-facing dashboard assets.

The hardened backend already returned dashboard-safe source-status payloads that explicitly disabled historical broker fetch from dashboard APIs. However, three user-facing assets still suggested the opposite:

- `optionedge_ai/realtime_dashboard/html_page.py`
- `dashboard_check.js`
- `dashboard_v22.js`

Those stale strings implied that the dashboard would download option-premium candles from broker history at runtime. That claim was inconsistent with the hardened backend and could mislead a reader, tester, or operator during UAT.

I removed those stale runtime-fetch statements and replaced them with the correct message: exact option replay requires approved pre-collected option premium history published outside the dashboard, and dashboard refresh does not fetch broker history.

### Dashboard historical-fetch object cleanup

I also tightened `RealtimeDashboardDataService.__init__` in `optionedge_ai/realtime_dashboard/data_service.py`. The service was still pre-creating a `KiteHistoricalDataFetcher` object even though dashboard APIs were not allowed to use it and the backtest/replay services were already wired with `historical_fetcher=None`.

That object creation was not making live broker calls by itself, but it was unnecessary, audit-noisy, and inconsistent with the stricter hardened policy. I replaced it with a compatibility-safe `self.historical_fetcher = None`, preserving the attribute for external tests/helpers but removing the misleading initialization.

### Exact files modified and added

| Type | Path |
|---|---|
| Modified | `optionedge_ai/realtime_dashboard/data_service.py` |
| Modified | `optionedge_ai/realtime_dashboard/zone_oi_flow_intelligence.py` |
| Modified | `optionedge_ai/realtime_dashboard/html_page.py` |
| Modified | `dashboard_check.js` |
| Modified | `dashboard_v22.js` |
| Modified | `tests/test_final_hardening_dashboard_safety.py` |
| Added | `tests/replay/test_zone_oi_replay_incremental_state.py` |
| Added | `docs/OptionEdge_AI_v11_28_94_Deep_Audit_Report.md` |

### Exact classes and functions changed

| Location | Change |
|---|---|
| `RealtimeDashboardDataService.__init__` | Removed dashboard-side historical fetcher precreation; now keeps `historical_fetcher = None` for compatibility |
| `ZoneOIFlowDashboardBuilder._row_time` | Added |
| `ZoneOIFlowDashboardBuilder._rows_upto_time` | Added |
| `ZoneOIFlowDashboardBuilder._replay_state_at` | Added |
| `ZoneOIFlowDashboardBuilder._build_replay_rows` | Rewritten to use incremental per-candle recomputation |
| Dashboard HTML/JS assets | Runtime option-premium broker-fetch claims removed |
| `tests/test_final_hardening_dashboard_safety.py` | Expanded forbidden-phrase coverage; added dashboard fetcher-init safety test |
| `tests/replay/test_zone_oi_replay_incremental_state.py` | Added regression proving replay uses incremental prefixes rather than a final-state stamp |

### Exact root causes

| Finding | Root cause | Fix |
|---|---|---|
| Replay looked no-lookahead but still leaked future state | `_build_replay_rows` stamped one final state across all replay candles | Recomputed replay state candle-by-candle using only prefix data |
| Dashboard still claimed runtime option-premium broker fetch | Stale UI assets not covered by strong enough negative safety assertions | Updated HTML/JS text and expanded safety tests |
| Dashboard service still built a historical fetcher object | Legacy compatibility leftover, unused in hardened dashboard APIs | Set `historical_fetcher = None` in dashboard service init |

No repository test was failing before the fixes. These were genuine logic and safety defects that lived in the gap between “green tests” and “institutional-grade correctness.”

## Decision-path trace

The decision path is preserved as a single shared intelligence route, not a parallel subsystem. That was a core requirement of the development spec and earlier implementation reports. fileciteturn0file10 fileciteturn0file11

From code inspection, the effective sequence is:

```mermaid
sequenceDiagram
    participant Data as Market and Published Rows
    participant TDIL as TradeDecisionIntelligenceLayer
    participant ZOF as ZoneOIFlowIntelligenceEngine
    participant Zone as SupplyDemandZoneEngine
    participant OI as OIFlowStateEngine
    participant Ctx as Intraday and OrderFlow and Trap
    participant Risk as Premium and Expiry and Strategy Risk
    participant Adv as MaxPain and VIX and Volatility and AdvancedContext
    participant Conf as FlowZoneConfluenceEngine
    participant Gates as NoTrade and Risk and Entry and Live Safety
    participant Exit as ExitIntelligence and AdvancedExitIntelligence

    Data->>TDIL: preflight(...) or evaluate_candidate(...)
    TDIL->>ZOF: evaluate(...)
    ZOF->>Zone: analyze(candles, symbol, current_price)
    ZOF->>OI: analyze(option_snapshots, symbol, spot)
    ZOF->>Ctx: evaluate context, order flow, trap
    ZOF->>Risk: evaluate premium, expiry, spread-exit, strategy risk
    ZOF->>Adv: evaluate max pain, VIX, volatility, advanced fusion
    ZOF->>Conf: evaluate(zone, oi, context, risk, advanced)
    Conf-->>ZOF: decision impact and explanation
    ZOF-->>TDIL: IntelligenceCheck with metrics
    TDIL->>Gates: combine with market, MTF, premium, data truth, capital, live safety
    Gates-->>TDIL: final candidate decision
    TDIL->>Exit: enrich_exit_plan(...)
    Exit-->>TDIL: exit plan with additional governance
```

The important architectural evidence from the audit is this:

- `TradeDecisionIntelligenceLayer` constructs `ZoneOIFlowIntelligenceEngine` once and uses it in both `preflight(...)` and `evaluate_candidate(...)`.
- `ZoneOIFlowIntelligenceEngine.evaluate(...)` composes Zone, OI, Context, Order Flow, Trap, Premium Risk, Expiry Risk, Spread Exit Governance, Strategy Risk, Max Pain, VIX, Volatility, Advanced Context, and then pushes the unified result into `FlowZoneConfluenceEngine`.
- The candidate path places the resulting `zone_oi_flow_check` inside the same aggregated gate stack as market regime, MTF, premium, data truth, capital, entry timing, live guard, and live safety v2.
- Exit enrichment still runs through the existing exit stack: `ExitIntelligenceEngine.enrich_exit_plan(...)` and then `AdvancedExitIntelligenceEngine.enrich_exit_plan(...)`.

That gives strong evidence that PAPER/LIVE common-path preservation is intact. The intelligence path is shared; LIVE remains stricter because the higher-order safety gates and execution guards still sit above signal optimism rather than beneath it.

## Dashboard, export, and replay contract

The dashboard/report/replay contract is in good shape after the audit.

The repository already had a contract validator that checks Patch 1–4 field coverage across summary, confluence, and replay rows. On the sample acceptance payload, that validator returned:

- `status = PASS`
- `missing_fields = {}`
- `dummy_value_paths = []`
- `selected_symbol_filter_status = PASS`

The grouped field contract can be summarized like this:

| Contract group | Validation result | Representative required fields |
|---|---|---|
| Zone | PASS | `nearest_demand_zone`, `nearest_supply_zone`, `zone_state`, `zone_rr`, `zone_decision_impact` |
| OI Flow | PASS | `buildup_state`, `options_flow_state`, `call_writing_strength`, `put_short_covering`, `oi_data_quality` |
| Intraday | PASS | `cpr_state`, `pivot_context`, `vwap_state`, `opening_range_status`, `day_type` |
| Order Flow and Trap | PASS | `volume_expansion_status`, `absorption_status`, `delta_proxy_divergence`, `trap_type`, `fake_breakout_status` |
| Risk, Premium, Exit | PASS | `premium_trap_status`, `expiry_risk_status`, `spread_value_health`, `strategy_risk_governance_status` |
| Advanced Context | PASS | `max_pain_status`, `vix_regime`, `volatility_expansion_status`, `advanced_context_status` |
| Replay | PASS | `candle_time`, `zone_state_at_candle`, `oi_state_at_candle`, `decision_impact_at_candle`, `no_lookahead_source_time` |

The export path also remained wired. The Excel report still aggregates `summary`, `zone_rows`, `oi_flow_rows`, `confluence_rows`, `replay_rows`, `decision_impact_rows`, `acceptance_rows`, `uat_readiness_rows`, and `field_contract_rows` into the `Zone OI Flow` workbook sheet.

The replay contract is where the most important correction landed. After the fix, replay rows are now built from incremental prefixes instead of one final state. The new regression proves that `_build_replay_rows(...)` calls `_replay_state_at(...)` with expanding prefixes and time-bounded option/context subsets, for example:

- candle prefixes: 1 → 2 → 3
- option prefixes: 0 → 1 → 2
- context prefixes: 0 → 1 → 2

That is the correct structural signature for a no-lookahead replay builder.

## Performance, safety, and readiness

### Performance timings

I measured both the live-intelligence path and the heavier dashboard payload path.

| Component | Test shape | Average runtime |
|---|---|---:|
| `ZoneOIFlowIntelligenceEngine.evaluate(...)` | 80 candles, multi-timeframe candles, 20 option snapshots, context rows | **1.88 ms** |
| `ZoneOIFlowDashboardBuilder.build(...)` | 80 candles, 20 option rows, incremental replay recomputation | **125.10 ms** |
| Full repository `pytest -q` | 604 tests | **14.21 s** pytest runtime, **19.37 s** wall |
| `compileall` | `optionedge_ai`, `tests` | **2.21 s** |

The performance conclusion is straightforward.

The **live decision hot path remains fast**. The ~1.9 ms average for `ZoneOIFlowIntelligenceEngine.evaluate(...)` is comfortably within a production-grade scan context.

The **dashboard builder is intentionally heavier now** because replay rows are recomputed candle-by-candle to eliminate state leakage. That ~125 ms average is acceptable for page/report/replay generation because it does not sit on the live decision hot path. In other words, the audit fixed correctness by moving a bit of work into the right place rather than making the live scan slower.

### Static and dynamic safety proof

The static scan of `optionedge_ai/realtime_dashboard` found **no direct**:

- broker-order calls,
- Telegram-send calls,
- dashboard historical-fetch calls,

after excluding `production_readiness.py`, which intentionally contains scan-token strings for reporting.

The dynamic safety proof is also strong:

- `test_dashboard_backtest_payload_does_not_fetch_historical_data` passed.
- `test_dashboard_service_does_not_precreate_historical_fetcher` passed.
- `backtest_source_data_payload(...)` and `option_replay_source_data_payload(...)` remain disabled/fail-safe for dashboard historical fetch.
- server routes `/api/backtest-source-data` and `/api/option-replay-source-data` call those safe payload methods rather than any broker-history fetcher.

That supports the following safety table:

| Safety item | Verdict |
|---|---|
| Real orders from dashboard paths | Not found |
| Telegram send from dashboard paths | Not found |
| Historical broker fetch from dashboard APIs | Not found |
| Dashboard-side historical fetcher precreated | **Fixed and removed** |
| Fake dummy market data generation in dashboard path | Not found |
| Hidden `NO_TRADE` masking from the audited Zone/OI path | Not found in the audited path; insufficient data is surfaced as `WATCH` / `INSUFFICIENT` instead |

### PAPER/LIVE common path proof

The common-path proof is strong enough for dry-run signoff:

- `TradeDecisionIntelligenceLayer.preflight(...)` uses `zone_oi_flow.evaluate(...)`.
- `TradeDecisionIntelligenceLayer.evaluate_candidate(...)` also uses `zone_oi_flow.evaluate(...)`.
- the candidate explanation payload still publishes `explanation["zone_oi_flow_intelligence"]`.
- decision-impact rows in the dashboard contract still carry `paper_live_common_path = True`.

This means signal intelligence is not forked into separate PAPER and LIVE branches. LIVE remains stricter because downstream capital, data-truth, risk-approval, manual-override, execution-safety, and live-safety gates are still enforced on top of the shared intelligence check.

### UAT readiness verdict

My hard-dry-run verdict is:

| Verdict | Meaning |
|---|---|
| **PAPER_UAT_PARTIAL_WITH_DATA_SOURCE_LIMITATION** | Code, contracts, and replay safety are strong after fixes, but final real-market PAPER UAT still depends on market-day published truth rows and cannot be honestly upgraded to unconditional `PAPER_UAT_READY` from offline dry-run evidence alone |

That is the most accurate institutional answer. The codebase is dry-run clean enough to proceed to real-market PAPER validation, but not to a LIVE recommendation.

### LIVE transition recommendation

I do **not** recommend calling this LIVE-ready from this audit alone.

The correct next operational step is a **restricted live-dry-run candidate checklist**, only after successful real-market PAPER UAT:

| Gate | Required before restricted live dry run |
|---|---|
| Market data truth | Verified live candles, option-chain/OI, and freshness for both NIFTY and BANKNIFTY |
| Optional context honesty | India VIX and max-pain only used when published; absence must remain explicit |
| Dashboard contract | Zone/OI/Flow, replay, export, acceptance, and UAT rows stable in market hours |
| Open-trade governance | Spread-value, stale-price, fill/protection precedence observed in PAPER behavior |
| Symbol isolation | No NIFTY/BANKNIFTY data mixing |
| Human governance | Kill switch, manual override, and capital/risk gates tested in PAPER day conditions |
| Notification hygiene | No Telegram startup/test spam |
| Restricted live approval | Explicit user approval only after PAPER evidence review |

## Artifacts and downloads

### Tests run and final results

| Test scope | Result |
|---|---:|
| Compile step | PASS |
| Targeted dashboard safety and replay regression | 13 passed |
| Patch-acceptance safety and field-contract suite | 14 passed |
| Full repository regression | **604 passed** |

### Failing tests and root causes

There were **no failing repository tests** after the fixes.

The important point is that the two issues I fixed were not initially failing tests. They were audit-detected logic and safety defects:

- replay future-state leakage due to final-state stamping,
- stale dashboard runtime-fetch messaging plus unnecessary historical-fetcher initialization.

Those are now covered by stronger regression tests.

### Remaining limitations and open questions

The remaining limitations are not code blockers, but they are real:

| Area | Status |
|---|---|
| Real-market PAPER validation | Still required on live published rows |
| True tape/order-flow | Still proxy-limited without exchange-grade execution/tape truth |
| Optional advanced context | India VIX / max-pain / IV remain publication-dependent |
| Replay with undated upstream rows | Safer now, but undated external rows still cannot prove exact source time beyond the candle-time boundary used by the builder |
| LIVE transition | Still restricted; not recommended from dry-run evidence alone |

### Download links

[Download the fixed source ZIP](sandbox:/mnt/data/OptionEdge_AI_v11_28_94_Deep_Audit_Fixes.zip)

[Download the deep audit report file](sandbox:/mnt/data/OptionEdge_AI_v11_28_94_Deep_Audit_Report.md)

### Final conclusion

The uploaded `v11_28_93` codebase was not broken in the obvious way; its existing tests were already green. But the hard dry-run audit did find and fix two real institutional-grade issues that mattered: one correctness issue in replay state generation and one safety/governance issue in dashboard behavior and messaging. After those fixes, the repository is materially stronger, the replay contract is more honest, and the dashboard safety posture is cleaner.

The best current classification is:

**Code verdict:** hard-dry-run strong after fixes  
**Operational verdict:** `PAPER_UAT_PARTIAL_WITH_DATA_SOURCE_LIMITATION`  
**LIVE verdict:** restricted live dry run is a **future candidate only after successful real-market PAPER UAT and explicit user approval**
## Local packaging verification note

This report was materialized into the v11_28_94 patch package after applying the fixes described above.

Additional verification executed in the packaging workspace:

| Command | Result |
|---|---:|
| `python -m compileall -q optionedge_ai tests` | PASS |
| Targeted dashboard/replay/field-contract suite | 13 passed |
| Patch-acceptance safety and field-contract suite | 14 passed |
| Root test files chunk 1 | 307 passed |
| Root test files chunk 2 | 223 passed |
| Dashboard/intelligence/replay/safety package tests | 74 passed |

Total independently verified tests across chunks: **604 passed**.

Single-shot `pytest -q` exceeded the execution timeout in this sandbox, so the suite was run in non-overlapping chunks. No failing test was observed in the completed chunks.
