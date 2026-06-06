# OptionEdge_AI Phase 14 — Position Risk Monitor + Payoff/Risk Graph Completion Report

## Scope
Phase 14 only. Added a registry-backed, read-only **Position Risk Monitor** with position-risk data contract, payoff/risk profile foundation, scenario rows, Greeks/protection/exit-trigger tables, and safe dashboard/API integration.

This phase is additive and preserves old developer/dashboard flows. It does not call broker/Kite/Telegram/order APIs, does not place LIVE orders, does not recompute decisions from dashboard refresh, and does not invent payoff rows when published leg data is missing.

## Files Added
- `optionedge_ai/realtime_dashboard/position_risk.py`
- `optionedge_ai/realtime_dashboard/page_renderers/position_risk_page.py`
- `tests/test_phase14_position_risk.py`
- `PHASE_14_POSITION_RISK_MONITOR_COMPLETION_REPORT.md`

## Files Modified
- `optionedge_ai/realtime_dashboard/page_registry.py`
- `optionedge_ai/realtime_dashboard/data_service.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/unified_cockpit.py`
- `optionedge_ai/realtime_dashboard/page_renderers/execution_truth_page.py`
- `optionedge_ai/realtime_dashboard/page_renderers/__init__.py`

## Main Classes / Functions Added
- `PositionRiskClassification`
- `PayoffScenarioRow`
- `PayoffRiskProfile`
- `PositionRiskRow`
- `PositionRiskDataContract`
- `PositionRiskBuilder`
- `build_position_risk()`
- `build_payoff_profile()`
- `classify_position_risk()`
- `render_position_risk_page()`
- `RealtimeDashboardDataService.position_risk_payload()`

## PositionRiskDataContract
The contract aggregates already-published rows only:
- open/closed trades
- position state
- trade lifecycle
- execution truth
- exit truth / spread-value truth
- strategy/decision truth
- Greeks/IV rows
- capital/risk rows
- alerts/audit rows

It exposes:
- open vs booked P&L separation
- entry/current spread value
- max profit/loss/breakeven
- payoff profile availability
- scenario rows
- Greeks rows
- protection verification rows
- exit trigger rows
- risk classification
- next action
- safety contract
- empty state

## Payoff / Risk Profile
A simple expiry payoff profile is generated only when exact published leg data exists. For a published two-leg debit spread, it calculates:
- max profit estimate from sampled payoff points
- max loss estimate from sampled payoff points
- breakeven
- payoff-at-expiry points
- scenario rows for -2%, -1%, 0%, +1%, +2% underlying moves

If leg data is missing or incomplete, the profile is marked unavailable with:
- `available=false`
- `unavailable_reason=MISSING_LEG_DATA`

No fake legs or fake payoff rows are generated.

## Risk Classification Rules
Implemented classifications:
- `PROTECTED_SAFE`
- `UNPROTECTED_UNSAFE`
- `FILL_UNVERIFIED_UNSAFE`
- `SPREAD_COLLAPSE_EXIT_REQUIRED`
- `THETA_BURN_RISK`
- `IV_CRUSH_RISK`
- `TARGET_NEAR`
- `SL_NEAR`
- `HOLD_SAFE`
- `POSITION_CLOSED`
- `DATA_MISSING`

## Position Risk Monitor Page
New registry-backed page:
- `page_id`: `positionrisk`
- `nav_group`: `Trades & Execution`
- `title`: `Position Risk Monitor`
- `data_contract_key`: `position_risk`
- `required_roles`: `ADMIN`, `TRADER`, `VIEWER`, `DEVELOPER_SUPPORT`
- `supports_selected_symbol`: `true`

The page renders:
- top position risk summary
- open vs booked P&L separation
- position summary table
- leg summary table
- payoff/risk profile table
- scenario table
- Greeks table
- protection verification table
- exit trigger table
- empty-state guidance
- safety contract

## Cockpit / Execution Drilldown Integration
- Phase 12 Unified Daily Trading Cockpit now includes a drilldown link to `Position Risk Monitor`.
- Phase 13 Execution Truth page now references `Position Risk Monitor` as a natural drilldown for payoff, Greeks and active-position risk.
- Heavy payoff/scenario tables are not embedded into the cockpit.

## Endpoint Added
- `GET /api/dashboard/position-risk`

The endpoint returns a lightweight projection over cached dashboard payload:
- `dashboard_behavior=READ_ONLY_PUBLISHED_POSITION_ROWS`
- `broker_kite_call=false`
- `telegram_api_call=false`
- `order_api_call=false`
- `decision_recompute_from_dashboard=false`

## Safety Preservation
- `.vscode/launch.json` was not modified.
- No VS Code profile was added.
- Old dashboard/server/main.py flows remain compatible.
- Existing Position Control / Exit Intelligence / Broker Truth pages were not removed.
- Phase 3 page registry preserved.
- Phase 4 Decision Truth UX preserved.
- Phase 5 login/RBAC preserved.
- Phase 6 role navigation preserved.
- Phase 7 auth persistence preserved.
- Phase 8 runtime binding preserved.
- Phase 9 credential vault preserved.
- Phase 10 Runtime Control Panel preserved.
- Phase 11 Config Governance preserved.
- Phase 12 Unified Cockpit preserved.
- Phase 13 Execution Truth preserved.
- No broker/Kite/Telegram/order API call was added.
- No decision recomputation from dashboard refresh was added.
- No fake/dummy/hardcoded market data was introduced.

## Proof of Preserved launch.json
`.vscode/launch.json` SHA-256:

```text
301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f
```

## Modified File Hashes
```text
65c813875415f50b475612b46092c0232ce5fb06ae4ce06081f3c808e5251bac  optionedge_ai/realtime_dashboard/position_risk.py
d92fbbeaa44c93469f2b70a852e9c630624aad1e481e14d4c5e64518316274ec  optionedge_ai/realtime_dashboard/page_renderers/position_risk_page.py
bfb653a6b2db9dddcb5bc98cf7aa09dda55e2a1befa21c8eaf66de7f31b6be42  optionedge_ai/realtime_dashboard/page_registry.py
8f8af5a49e81bdf96c534e5b00aeef513923922c0e9e3b32cac0c14a671370a3  optionedge_ai/realtime_dashboard/data_service.py
97e8da242f13a8206a76c555c1cc77cbbbdc88d2ff75f2843f0df457e5aa77c5  optionedge_ai/realtime_dashboard/server.py
05a6f0f6e2d224bfc9f9b4a819283f344328f2562171d42c874be81fe2f57553  optionedge_ai/realtime_dashboard/unified_cockpit.py
b0bffddbb38bef4de2ec9981414cce8d99e0fcb389c82dbb6704904ef68e86f5  optionedge_ai/realtime_dashboard/page_renderers/execution_truth_page.py
a4303728144f555467ffcd231a95bf084cb9977ce21bdd08b0fa76743baf02db  optionedge_ai/realtime_dashboard/html_page.py
```

## Tests Run
Targeted Phase 14:

```bash
PYTHONPATH=. pytest -q tests/test_phase14_position_risk.py
```

Result:

```text
8 passed in 0.60s
```

Full safe regression:

```bash
PYTHONPATH=. pytest -q tests/test_phase1a_decision_truth_telemetry.py tests/test_phase1b_executable_pricing_truth.py tests/test_phase1c_expiry_strike_optimizer.py tests/test_phase1d_tradable_late_entry.py tests/test_phase1e_spread_value_exit_truth.py tests/test_phase1f_backtest_truth_loss_attribution.py tests/test_phase2_dashboard_decision_truth_integration.py tests/test_phase3_dashboard_page_registry.py tests/test_phase4_decision_truth_ux_polish.py tests/test_phase5_login_rbac_runtime.py tests/test_phase6_role_navigation_admin_ux.py tests/test_phase7_local_auth_hardening.py tests/test_phase8_runtime_binding.py tests/test_phase9_credential_vault.py tests/test_phase10_runtime_control_panel.py tests/test_phase11_config_governance.py tests/test_phase12_unified_daily_cockpit.py tests/test_phase13_execution_truth.py tests/test_phase14_position_risk.py tests/test_v11_28_25_loss_prevention_hardening.py tests/test_v11_28_29_desk_grade_strategy_execution_proof.py tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py tests/test_v11_28_36_strategy_factory_2.py tests/test_patch85_backtest_result_trade_details.py tests/test_patch80_parallel_fast_scan.py
```

Result:

```text
193 passed in 2.35s
```

Compile validation:

```bash
python -m compileall -q optionedge_ai tests/test_phase14_position_risk.py
```

Result: passed.

## Failed Tests / Root Cause
Initial targeted test run had two issues:
1. Closed-position P&L assertion failed because the builder initially used `open_rows or state_rows or closed_rows`, so closed rows were ignored when open rows existed. Root-cause fix: changed source aggregation to include open + state + closed rows together.
2. Test used an outdated constructor argument `db_path` for `RealtimeDashboardDataService`. Root-cause fix: updated test to use the existing `db_url=sqlite:///...` constructor pattern.

Final targeted and full regression tests passed.

## Remaining Limitations
- Payoff profile is a foundation-level simple expiry payoff model based on published leg rows. It does not yet render a chart canvas; it provides payoff/scenario tables ready for later visualization.
- Complex multi-leg exotic strategies may need a richer payoff engine in a later phase.
- Greeks and IV are displayed only when already-published rows exist. The dashboard does not fetch live Greeks.

## Next Phase
Phase 15 should focus on **Dashboard Performance / Lazy Loading / Page APIs**.
