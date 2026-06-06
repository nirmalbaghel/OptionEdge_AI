# OptionEdge_AI Phase 1C — ExpirySelectionEngine + StrikeCombinationOptimizer Completion Report

## Scope
Phase 1C only. Institutional expiry selection and strike/spread candidate optimization were added after Phase 1B executable pricing truth. No dashboard redesign, late-entry/tradability engine, spread-value exit hardening, production-equivalent backtest, fake data, or LIVE order behavior was added.

## Baseline Requirement
The coverage-verified audit and Phase 0 report required replacing blind inherited expiry and deterministic ATM + one-step OTM spread construction with institutional multi-expiry, multi-strike, multi-width candidate evaluation. Phase 1C uses the Phase 1B `ExecutableSpreadPricingEngine` for every generated candidate.

## Files Added
- `optionedge_ai/strategy_construction/__init__.py`
- `optionedge_ai/strategy_construction/expiry_selection_engine.py`
- `optionedge_ai/strategy_construction/strike_combination_optimizer.py`
- `tests/test_phase1c_expiry_strike_optimizer.py`
- `PHASE_1C_EXPIRY_STRIKE_OPTIMIZER_COMPLETION_REPORT.md`

## Files Modified
- `optionedge_ai/orchestration/decision_pipeline.py`
- `optionedge_ai/decision_truth/models.py`
- `optionedge_ai/decision_truth/proof_builder.py`

## Main Classes Added
- `ExpirySelectionEngine`
- `ExpirySelectionResult`
- `ExpiryCandidate`
- `StrikeCombinationOptimizer`
- `StrikeCombinationOptimizationResult`
- `StrikeCandidate`

## Main Behavior Implemented
- Added expiry scoring across current/same-day/nearest weekly/next weekly/monthly candidates where data or metadata exists.
- Expiry scoring considers DTE, theta-minute risk, gamma risk, IV score, expected move, liquidity, bid/ask depth score, OI/volume score, event risk, strategy compatibility, and capital fit.
- `NO_EXPIRY_SAFE` is returned when all available expiries fail scoring/risk checks.
- Added multi-strike/multi-width candidate generation for directional debit/credit spread families.
- Generated candidates include ATM, ITM/slightly ITM, OTM, two-step width, expected-move width, delta-band candidates where delta exists, and target-zone candidates where target/support/resistance exists.
- Every candidate is priced with Phase 1B `ExecutableSpreadPricingEngine`.
- Candidate ranking uses executable RR, executable max profit/loss, executable breakeven, fill quality, bid/ask/depth, expected move coverage, liquidity, premium/theta risk, and capital fit where available.
- Rejected candidates expose explicit reasons such as `ZERO_BID`, `MISSING_ASK`, `WIDE_BID_ASK`, `WEAK_DEPTH`, `POOR_EXECUTABLE_RR`, `EXPECTED_MOVE_NOT_ENOUGH`, `CAPITAL_FIT_FAILED`, `PREMIUM_TOO_EXPENSIVE`, `THETA_DECAY_TOO_HIGH`, and `DATA_UNSAFE`.
- `FinalStrikeEngine` is preserved as a labelled compatibility fallback only when the optimizer cannot generate candidates for an unsupported/complex structure. It is not used to silently override `NO_EXPIRY_SAFE` or unsafe optimizer decisions.
- `StrategyDecisionTruth` now carries expiry candidate table, selected expiry score, rejected expiries, strike candidate ranking table, selected candidate reason, and rejected strike combinations.

## Pipeline Wiring
- `DecisionPipeline.__init__()` now initializes `ExpirySelectionEngine` and `StrikeCombinationOptimizer`.
- The strike-selection stage now runs expiry selection before structure construction.
- When an expiry is approved, the strike optimizer evaluates executable candidates using the Phase 1B pricing engine.
- `NO_EXPIRY_SAFE` and unsafe optimizer results reject the candidate rather than hiding the issue with a normal NO_TRADE fallback.
- Compatibility fallback is clearly labelled as `FALLBACK_FINAL_STRIKE_ENGINE_USED` when optimizer cannot run for unsupported structures.
- Existing Phase 1B executable pricing still runs before RR/EV, so selected optimized candidates remain priced using bid/ask/depth truth.

## Safety Preservation
- `.vscode/launch.json` was not modified.
- Dashboard code/layout was not redesigned.
- No fake/dummy/hardcoded market data was introduced.
- No LIVE order path was executed in tests.
- NIFTY/BANKNIFTY scope remains unchanged.
- YAML/config preference remains unchanged.
- Late-entry/tradability, exit truth, and production-equivalent backtest remain future phases.

## Test Commands Run
```bash
PYTHONPATH=. pytest -q tests/test_phase1a_decision_truth_telemetry.py tests/test_phase1b_executable_pricing_truth.py tests/test_phase1c_expiry_strike_optimizer.py tests/test_v11_28_25_loss_prevention_hardening.py tests/test_v11_28_29_desk_grade_strategy_execution_proof.py tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py tests/test_v11_28_36_strategy_factory_2.py tests/test_patch85_backtest_result_trade_details.py tests/test_patch80_parallel_fast_scan.py
```

Result:
```text
46 passed in 1.56s
```

Compile validation:
```bash
python -m compileall -q optionedge_ai tests/test_phase1c_expiry_strike_optimizer.py
```

Result: Passed.

## Tests Added / Covered
- Same-day high theta rejected when expected move speed is weak.
- Next weekly selected when nearest expiry theta risk dominates.
- No expiry safe returns `NO_EXPIRY_SAFE`.
- Multiple spread widths are generated and ranked.
- ATM + one-step spread is not automatically selected when another candidate has better executable quality/RR.
- Zero bid candidate is rejected.
- Missing ask candidate is rejected.
- Wide spread / weak depth candidates are rejected.
- Best executable RR candidate can be selected.
- Rejected candidate reasons are recorded.
- `StrategyDecisionTruth` contains expiry and strike candidate ranking.
- Phase 1A and Phase 1B regression tests still pass.

## Remaining Limitations
- The optimizer can only evaluate expiries for which the current chain or metadata provides rows. It does not fetch new expiry chains from broker/API in this phase.
- Delta-band and target-zone candidates are used only where data exists.
- Complex/non-directional strategies continue to use labelled compatibility fallback when optimizer cannot generate safe candidates.
- Late-entry/tradability hardening is not implemented in this phase; it remains Phase 1D.
- Spread-value exit truth hardening remains Phase 1E.
- Production-equivalent backtest remains Phase 1F/1G.

## Next Phase
Phase 1D — TradableOpportunityEngine + TrendMaturityAndLateEntryDetector.
