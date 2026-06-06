# OptionEdge_AI Phase 18 Completion Report

## Phase
Phase 18: Backtest Replay Pro / Real Option Replay Trust UX

## Summary
Implemented a read-only, registry-backed Backtest Replay Pro / Replay Trust layer. The page and data contract show whether a replay/backtest used real option premium data, partial option premium data, index proxy data, unknown data, or missing data. The implementation uses already-published dashboard/replay/backtest/option-premium/manifest rows only and does not call broker/Kite/Telegram/order APIs, does not fetch historical data, and does not recompute live decisions.

## Files Added
- `optionedge_ai/realtime_dashboard/backtest_replay_trust.py`
- `optionedge_ai/realtime_dashboard/page_renderers/backtest_replay_trust_page.py`
- `tests/test_phase18_backtest_replay_trust.py`
- `PHASE_18_BACKTEST_REPLAY_TRUST_COMPLETION_REPORT.md`

## Files Modified
- `optionedge_ai/realtime_dashboard/data_service.py`
- `optionedge_ai/realtime_dashboard/page_registry.py`
- `optionedge_ai/realtime_dashboard/page_api.py`
- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `optionedge_ai/realtime_dashboard/unified_cockpit.py`
- `optionedge_ai/realtime_dashboard/strategy_scenario.py`
- `optionedge_ai/realtime_dashboard/page_renderers/__init__.py`

## Classes / Functions Added
- `BacktestReplayTrustDataContract`
- `BacktestReplayTrustBuilder`
- `build_backtest_replay_trust()`
- `classify_replay_truth()`
- `build_trust_warnings()`
- `render_backtest_replay_trust_page()`
- `BACKTEST_REPLAY_TRUST_SECTION_IDS`
- `RealtimeDashboardDataService.backtest_replay_trust_payload()`

## Data Contract
`BacktestReplayTrustDataContract` includes:
- selected symbol, replay date, mode
- replay truth mode
- data quality score
- option data coverage percent
- candle coverage percent
- replay manifest status
- source dataset/source contract
- selected strategy, trade ID, decision ID
- entry/exit time
- entry/exit spread value
- gross/net P&L and P&L state
- replay timeline rows
- decision journey rows
- strategy leg rows
- option premium rows
- data quality rows
- trust warning rows
- unavailable reason
- safety contract

## Replay Truth Classification
Implemented:
- `REAL_OPTION_PREMIUM`
- `PARTIAL_OPTION_PREMIUM`
- `INDEX_PROXY`
- `DATA_MISSING`
- `UNKNOWN`

## Trust Warnings
Implemented:
- `OPTION_PREMIUM_MISSING`
- `INDEX_PROXY_USED`
- `PARTIAL_OPTION_DATA`
- `LOW_DATA_QUALITY`
- `MISSING_REPLAY_MANIFEST`
- `MISSING_LEG_REPLAY`
- `MISSING_EXIT_PRICE`
- `PNL_NOT_TRUSTED`
- `BACKTEST_RESULT_INCOMPLETE`

## Missing Data / Proxy Behavior
If replay/option premium rows are missing, the page does not invent trades, option prices, spreads, or P&L. It shows a safe unavailable state with warnings. If replay data is index-proxy based, the page marks `INDEX_PROXY_USED` and treats P&L as not fully trusted.

## Dashboard Page
Added registry-backed page:
- `page_id`: `backtestreplaytrust`
- `nav_group`: `Review & Backtest`
- `title`: `Backtest Replay Pro / Replay Trust`
- `data_contract_key`: `backtest_replay_trust`
- `supports_selected_symbol`: `true`
- `required_roles`: `ADMIN`, `TRADER`, `VIEWER`, `DEVELOPER_SUPPORT`

The page renders:
- replay truth banner
- replay truth mode
- data quality score
- option/candle coverage
- manifest status
- selected strategy / trade / decision / P&L
- replay timeline table
- decision journey table
- strategy leg table
- option premium table
- data quality table
- trust warning table
- safety contract

## Endpoint / Page API Integration
Added direct endpoint:
- `GET /api/dashboard/backtest-replay-trust`

Registered page API:
- `GET /api/dashboard/page/backtestreplaytrust`

The endpoint and page API are projections over cached/published dashboard payloads only.

## Drilldown Integration
Added drilldown links:
- Unified Daily Trading Cockpit → Backtest Replay Trust
- Strategy Payoff + Scenario Matrix → Backtest Replay Trust

Heavy replay timelines are not embedded into the cockpit.

## Backward Compatibility
Preserved:
- old developer flow
- existing dashboard/server/main.py flows
- existing Date Backtest / Backtest Replay Pro methods/endpoints
- Phase 3 page registry
- Phase 4 Decision Truth UX
- Phase 5 login/RBAC
- Phase 6 role-aware navigation/admin UX
- Phase 7 local auth persistence
- Phase 8 runtime binding
- Phase 9 credential vault
- Phase 10 runtime control panel
- Phase 11 config governance
- Phase 12 unified cockpit
- Phase 13 execution truth
- Phase 14 position risk monitor
- Phase 15 page APIs/performance layer
- Phase 16 Option Chain Pro
- Phase 17 Strategy Scenario Matrix

## Safety Proof
The new Phase 18 modules/tests do not include broker/Kite/Telegram/order/historical-fetch calls. Safety flags returned by the endpoint/page contract include:
- `broker_kite_call: false`
- `telegram_api_call: false`
- `order_api_call: false`
- `historical_fetch_from_dashboard: false`
- `decision_recompute_from_dashboard: false`
- `fake_dummy_values: false`

## .vscode/launch.json Preservation
SHA256 preserved:

```text
301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f
```

## Test Commands Run

Targeted Phase 18:

```bash
PYTHONPATH=. pytest -q tests/test_phase18_backtest_replay_trust.py
```

Result:

```text
10 passed in 0.67s
```

Full safe regression:

```bash
PYTHONPATH=. pytest -q tests/test_phase1a_decision_truth_telemetry.py tests/test_phase1b_executable_pricing_truth.py tests/test_phase1c_expiry_strike_optimizer.py tests/test_phase1d_tradable_late_entry.py tests/test_phase1e_spread_value_exit_truth.py tests/test_phase1f_backtest_truth_loss_attribution.py tests/test_phase2_dashboard_decision_truth_integration.py tests/test_phase3_dashboard_page_registry.py tests/test_phase4_decision_truth_ux_polish.py tests/test_phase5_login_rbac_runtime.py tests/test_phase6_role_navigation_admin_ux.py tests/test_phase7_local_auth_hardening.py tests/test_phase8_runtime_binding.py tests/test_phase9_credential_vault.py tests/test_phase10_runtime_control_panel.py tests/test_phase11_config_governance.py tests/test_phase12_unified_daily_cockpit.py tests/test_phase13_execution_truth.py tests/test_phase14_position_risk.py tests/test_phase15_dashboard_page_api_performance.py tests/test_phase16_option_chain_pro.py tests/test_phase17_strategy_scenario.py tests/test_phase18_backtest_replay_trust.py tests/test_v11_28_25_loss_prevention_hardening.py tests/test_v11_28_29_desk_grade_strategy_execution_proof.py tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py tests/test_v11_28_36_strategy_factory_2.py tests/test_patch85_backtest_result_trade_details.py tests/test_patch80_parallel_fast_scan.py
```

Result:

```text
233 passed in 3.29s
```

Compile validation:

```bash
python -m compileall -q optionedge_ai tests/test_phase18_backtest_replay_trust.py
```

Result: passed.

## Failed Tests / Root Cause
No final failed tests. No code-level regression remained.

## Remaining Limitations
This phase does not build a historical data collector or option premium fetcher. It only displays and classifies already-published replay/backtest/option-premium/manifest rows. Full interactive replay playback controls can be refined in a future UI phase without changing this safe data contract.
