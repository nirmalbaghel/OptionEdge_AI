# OptionEdge_AI Phase 1F — ProductionEquivalentBacktestEngine + LossReasonAttributionEngine Completion Report

## Scope
Phase 1F only. Backtest/replay truth separation and root-cause loss attribution were implemented after Phase 1E spread-value exit truth. No dashboard redesign, fake data, LIVE order behavior, or risk-gate bypass was added.

## Baseline Requirement
The coverage-verified audit required Date Backtest / Backtest Replay Pro to distinguish `INDEX_PROXY_BACKTEST`, `PARTIAL_OPTION_DATA_BACKTEST`, and `REAL_OPTION_PREMIUM_BACKTEST`, and to never label proxy P&L as exact option premium P&L. It also required a loss-attribution layer that can identify reasons such as late entry, wrong expiry/strike, premium/theta decay, liquidity/execution cost, spread-collapse exit delay, data proxy artifact, broker fill mismatch, fill unverified, and position mismatch.

## Files Added
- `optionedge_ai/backtesting/production_equivalent_backtest_engine.py`
- `optionedge_ai/backtesting/loss_reason_attribution_engine.py`
- `tests/test_phase1f_backtest_truth_loss_attribution.py`
- `PHASE_1F_PRODUCTION_BACKTEST_LOSS_ATTRIBUTION_COMPLETION_REPORT.md`

## Files Modified
- `optionedge_ai/backtesting/__init__.py`
- `optionedge_ai/backtesting/datewise_replay_service.py`
- `optionedge_ai/decision_truth/models.py`
- `optionedge_ai/decision_truth/proof_builder.py`

## Main Classes Added
- `ProductionEquivalentBacktestEngine`
- `BacktestTruthResult`
- `LossReasonAttributionEngine`
- `LossAttributionResult`

## Main Behavior Implemented
- Added explicit backtest truth classification:
  - `INDEX_PROXY_BACKTEST`
  - `PARTIAL_OPTION_DATA_BACKTEST`
  - `REAL_OPTION_PREMIUM_BACKTEST`
- `REAL_OPTION_PREMIUM_BACKTEST` is allowed only when exact historical option premium replay and historical option-chain snapshot proof exist.
- `PARTIAL_OPTION_DATA_BACKTEST` is used when option premium replay exists but required truth layers such as option-chain snapshots or executable bid/ask proof are incomplete.
- `INDEX_PROXY_BACKTEST` remains the safe fallback when exact option premium/chain truth is missing.
- Proxy mode now surfaces the strong warning: `Index-proxy estimate only. This is not exact option premium P&L.`
- Datewise replay output now exposes:
  - `backtest_mode`
  - `production_path_used`
  - `exact_option_premium_used`
  - `option_chain_snapshot_used`
  - `executable_bid_ask_used`
  - `expiry_optimizer_used`
  - `strike_optimizer_used`
  - `late_entry_detector_used`
  - `spread_value_exit_truth_used`
  - `missing_truth_layers`
  - `missing_data_impact`
  - `warning`
- Trade detail rows now include loss-attribution fields:
  - `primary_loss_reason`
  - `secondary_loss_reasons`
  - `loss_attribution_confidence`
  - `loss_attribution_evidence`
  - `loss_attribution_data_truth_warning`
  - `loss_attribution_recommendation`
  - `next_fix_area`
- `StrategyDecisionTruth` now includes backtest truth and loss-attribution fields for later dashboard/report use.

## Loss Reasons Supported
- `BAD_DIRECTION`
- `LATE_ENTRY`
- `WRONG_EXPIRY`
- `WRONG_STRIKE`
- `BAD_SPREAD_WIDTH`
- `PREMIUM_TOO_EXPENSIVE`
- `THETA_DECAY`
- `IV_CRUSH`
- `LIQUIDITY_EXECUTION_COST`
- `SPREAD_COLLAPSE_EXIT_DELAY`
- `DATA_PROXY_ARTIFACT`
- `BROKER_FILL_MISMATCH`
- `DATA_UNSAFE`
- `EXIT_PROTECTION_MISSING`
- `FILL_UNVERIFIED`
- `POSITION_MISMATCH`

## Production-Equivalent Replay Truth
This phase does not fabricate missing historical option data. Production-equivalent replay is marked only when the required data exists. If option premium candles or option-chain snapshots are missing, the system fails closed to partial/proxy truth with explicit warnings.

## Safety Preservation
- `.vscode/launch.json` was not modified.
- Dashboard code/layout was not redesigned.
- `optionedge_ai/realtime_dashboard/html_page.py` was not modified.
- No fake/dummy/hardcoded market data was introduced.
- No LIVE order path was executed in tests.
- NIFTY/BANKNIFTY scope remains unchanged.
- YAML/config preference remains unchanged.

## Proof of Preserved Files
- `.vscode/launch.json` SHA-256: `301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f`
- `optionedge_ai/realtime_dashboard/html_page.py` SHA-256: `a989ecdf3c7fa260bcf734a83f79d8d0b5e20756677ca8c34657684f7099739d`

## Test Commands Run
```bash
PYTHONPATH=. pytest -q tests/test_phase1a_decision_truth_telemetry.py tests/test_phase1b_executable_pricing_truth.py tests/test_phase1c_expiry_strike_optimizer.py tests/test_phase1d_tradable_late_entry.py tests/test_phase1e_spread_value_exit_truth.py tests/test_phase1f_backtest_truth_loss_attribution.py tests/test_v11_28_25_loss_prevention_hardening.py tests/test_v11_28_29_desk_grade_strategy_execution_proof.py tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py tests/test_v11_28_36_strategy_factory_2.py tests/test_patch85_backtest_result_trade_details.py tests/test_patch80_parallel_fast_scan.py
```

Result:
```text
76 passed in 1.73s
```

Compile validation:
```bash
python -m compileall -q optionedge_ai tests/test_phase1f_backtest_truth_loss_attribution.py
```

Result: Passed.

## Tests Added / Covered
- Proxy mode shows a strong warning.
- Real option mode requires option premium candles and option-chain snapshots.
- Partial data mode shows missing truth layers.
- `INDEX_PROXY_BACKTEST` never claims exact option P&L.
- `REAL_OPTION_PREMIUM_BACKTEST` exposes executable pricing truth flag.
- Loss attribution identifies `LATE_ENTRY`.
- Loss attribution identifies `WRONG_EXPIRY`.
- Loss attribution identifies `WRONG_STRIKE`.
- Loss attribution identifies `BAD_SPREAD_WIDTH`.
- Loss attribution identifies `PREMIUM_TOO_EXPENSIVE`.
- Loss attribution identifies `THETA_DECAY`.
- Loss attribution identifies `LIQUIDITY_EXECUTION_COST`.
- Loss attribution identifies `SPREAD_COLLAPSE_EXIT_DELAY`.
- Loss attribution identifies `DATA_PROXY_ARTIFACT`.
- Loss attribution identifies `BROKER_FILL_MISMATCH`, `FILL_UNVERIFIED`, and `POSITION_MISMATCH` where evidence exists.
- Phase 1A, Phase 1B, Phase 1C, Phase 1D, and Phase 1E regression tests still pass.

## Remaining Limitations
- Production-equivalent replay can only run where real historical option premium candles and option-chain snapshots exist. This phase does not collect that data.
- ChronoMarket Vault or another validated historical dataset publisher is still required for deep real-option replay coverage.
- Dashboard UI has not yet been updated to display the new truth/loss-attribution fields. That is Phase 2.
- The current Datewise replay remains compatible with existing proxy mode; exact production-path parity depends on historical data availability.

## Next Phase
Phase 2 — Dashboard Integration for Decision Truth Outputs.
