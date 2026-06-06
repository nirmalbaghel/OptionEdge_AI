# OptionEdge_AI Phase 15 — Dashboard Performance / Lazy Loading / Page APIs Completion Report

## Scope
Phase 15 only. Added registry-backed page-specific dashboard APIs, page API metadata for lazy-loading, page payload envelopes, row-limit safety, and a lightweight dashboard latency profiler. Existing dashboard/server/main.py flows remain compatible.

## Files Added
- `optionedge_ai/realtime_dashboard/page_api.py`
- `tests/test_phase15_dashboard_page_api_performance.py`
- `PHASE_15_DASHBOARD_PERFORMANCE_PAGE_APIS_COMPLETION_REPORT.md`

## Files Modified
- `optionedge_ai/realtime_dashboard/data_service.py`
- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/html_page.py`

## Main Classes / Functions Added
- `DashboardPageApiDefinition`
- `DashboardLatencyRecord`
- `DashboardLatencyProfiler`
- `SAFETY_CONTRACT`
- `get_dashboard_page_api_registry()`
- `get_dashboard_page_api_definition()`
- `lazy_loading_metadata()`
- `clamp_limit()`
- `count_payload_rows()`
- `build_page_payload_envelope()`
- `RealtimeDashboardDataService.dashboard_page_api_registry_payload()`
- `RealtimeDashboardDataService.dashboard_page_payload()`
- `RealtimeDashboardDataService.dashboard_performance_payload()`

## DashboardPageApiRegistry
The new page API registry maps registry-backed dashboard pages to lightweight page-specific API metadata:

- `api_path`
- `data_contract_key`
- `supports_selected_symbol`
- `default_row_limit`
- `max_row_limit`
- `lazy_load_enabled`
- `refresh_policy`
- `safety_contract`

Registry-backed pages covered include:

- `commandcockpit`
- `decisiontruth`
- `executiontruth`
- `positionrisk`
- `runtimecontrol`
- `configgovernance`
- `userrights`

## Page-Specific APIs
Added generic page endpoint support:

- `GET /api/dashboard/page-registry`
- `GET /api/dashboard/page/<page_id>`
- `GET /api/dashboard/performance`

The existing endpoints remain preserved:

- `/api/summary`
- `/api/dashboard/unified-cockpit`
- `/api/dashboard/execution-truth`
- `/api/dashboard/position-risk`

## Page Payload Envelope
Every page-specific payload is returned through a standard envelope:

- `status`
- `page_id`
- `data_contract_key`
- `payload`
- `row_count`
- `payload_size_bytes`
- `latency`
- `selected_symbol`
- `mode`
- `date/start/end`
- `safety_contract`
- `empty_state`
- `row_limit`
- `next_refresh_hint`

## Row-Limit / Truncation Safety
Large list payloads are recursively clamped according to page-specific limits. The response reports:

- requested limit
- effective limit
- whether requested limit was clamped
- default limit
- max limit
- truncated yes/no
- total rows before limit
- rendered rows

This is a performance safety foundation and does not invent or alter market values.

## DashboardLatencyProfiler
The profiler records metadata only:

- request start/end
- duration in ms
- page ID
- payload size bytes
- row count
- cache hit flag
- slow warning
- slow reason
- generated timestamp

It does not inspect broker data, does not start runtime, and does not recompute trading decisions.

## Performance Endpoint
`GET /api/dashboard/performance` exposes:

- recent page API latency rows
- slow pages
- page summary
- payload size summary
- row count summary
- safe recommendations

## Lazy-Loading Metadata
`DASHBOARD_HTML` now embeds safe page API metadata in:

`<script id="phase15PageApiMetadata">window.OPTIONEDGE_PAGE_API_REGISTRY = ...</script>`

This prepares the frontend for future lazy-loading without rewriting the full dashboard frontend in this phase. Existing dashboard rendering still works.

## Safety / No External Calls
Phase 15 page APIs are projections over existing cached/published dashboard payloads only.

They do not:

- call broker/Kite
- call Telegram
- place orders
- start runtime
- apply config changes
- recompute decisions
- create fake market data

## Backward Compatibility
Preserved:

- old developer flow
- VS Code launch profiles
- old `/api/summary`
- existing page-specific endpoints
- Phase 3 page registry
- Phase 4 Decision Truth UX
- Phase 5 login/RBAC
- Phase 6 role-aware navigation/admin UX
- Phase 7 local auth session persistence
- Phase 8 runtime binding
- Phase 9 credential vault
- Phase 10 Runtime Control Panel
- Phase 11 Config Governance
- Phase 12 Unified Cockpit
- Phase 13 Execution Truth
- Phase 14 Position Risk Monitor

## Proof of `.vscode/launch.json` Preservation
SHA-256:

`301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f`

## Test Commands Run

Targeted Phase 15:

```bash
cd /mnt/data/phase15_work && PYTHONPATH=. pytest -q tests/test_phase15_dashboard_page_api_performance.py
```

Result:

```text
9 passed in 0.85s
```

Full safe regression:

```bash
cd /mnt/data/phase15_work && PYTHONPATH=. pytest -q tests/test_phase1a_decision_truth_telemetry.py tests/test_phase1b_executable_pricing_truth.py tests/test_phase1c_expiry_strike_optimizer.py tests/test_phase1d_tradable_late_entry.py tests/test_phase1e_spread_value_exit_truth.py tests/test_phase1f_backtest_truth_loss_attribution.py tests/test_phase2_dashboard_decision_truth_integration.py tests/test_phase3_dashboard_page_registry.py tests/test_phase4_decision_truth_ux_polish.py tests/test_phase5_login_rbac_runtime.py tests/test_phase6_role_navigation_admin_ux.py tests/test_phase7_local_auth_hardening.py tests/test_phase8_runtime_binding.py tests/test_phase9_credential_vault.py tests/test_phase10_runtime_control_panel.py tests/test_phase11_config_governance.py tests/test_phase12_unified_daily_cockpit.py tests/test_phase13_execution_truth.py tests/test_phase14_position_risk.py tests/test_phase15_dashboard_page_api_performance.py tests/test_v11_28_25_loss_prevention_hardening.py tests/test_v11_28_29_desk_grade_strategy_execution_proof.py tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py tests/test_v11_28_36_strategy_factory_2.py tests/test_patch85_backtest_result_trade_details.py tests/test_patch80_parallel_fast_scan.py
```

Result:

```text
202 passed in 3.05s
```

Compile validation:

```bash
cd /mnt/data/phase15_work && python -m compileall -q optionedge_ai tests/test_phase15_dashboard_page_api_performance.py
```

Result: passed.

## Failed Tests / Root Cause
No final failed tests. Targeted and full regression passed.

## Remaining Limitations
- This phase adds safe page API contracts and lazy-loading metadata, but does not fully rewrite the frontend to fetch every page lazily on visibility. That should be handled later as UI refinement.
- Page-specific payloads still use `dashboard_payload()` as their safe source projection. Future optimization can split source reads further into true per-page backend source fetches.
- Latency profiler is in-memory and resets when the dashboard process restarts.
