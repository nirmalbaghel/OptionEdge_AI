# OptionEdge_AI Phase 8 — Auth-Gated Runtime Startup + Dashboard Session Binding Completion Report

## Scope
Phase 8 only. Authenticated dashboard sessions were safely bound to a controlled runtime startup foundation without directly launching raw `main.py` from browser login, without forcing login/RBAC onto old developer flows, and without touching broker/Kite/order execution paths.

## Files Added
- `optionedge_ai/realtime_dashboard/auth/runtime_binding.py`
- `tests/test_phase8_runtime_binding.py`
- `PHASE_8_AUTH_GATED_RUNTIME_BINDING_COMPLETION_REPORT.md`

## Files Modified
- `optionedge_ai/realtime_dashboard/auth/__init__.py`
- `optionedge_ai/realtime_dashboard/server.py`

## Main Classes / Functions Added
- `RuntimeStartupPolicy`
- `RuntimeBindingConfig`
- `RuntimeStartupRequest`
- `RuntimeStartupResult`
- `RuntimeBindingRecord`
- `RuntimeBindingStore`
- `ControlledRuntimeAdapter`
- `normalize_runtime_policy()`
- `runtime_binding_config_from_settings()`
- `build_runtime_startup_request()`

## Runtime Startup Policy
`RuntimeStartupPolicy` supports:
- `disabled`
- `dashboard_login_only`
- `manual_start_required`
- `paper_only`
- `restricted_live_requires_admin`
- `dry_run_only`
- `no_raw_main_py_from_browser`

Policy validation blocks unsafe starts before any runtime binding is created.

## ControlledRuntimeAdapter
`ControlledRuntimeAdapter` exposes:
- `validate_start_request()`
- `prepare_runtime_context()`
- `start_runtime()`
- `stop_runtime()`
- `runtime_status()`
- `bind_to_session()`
- `unbind_from_session()`

The adapter is a safe foundation only. It does not import broker modules, does not call Kite, does not place orders, does not run `DecisionPipeline`, and does not launch raw application entry points from browser login.

## Policy-Gated Runtime Rules Implemented
- Runtime binding disabled keeps dashboard/developer flow intact.
- `VIEWER` cannot start runtime.
- `DEVELOPER_SUPPORT` cannot start runtime by default.
- `TRADER` can start `PAPER` runtime when policy allows.
- `TRADER` cannot start `LIVE`; trader live request is forced/denied by policy.
- `ADMIN` can start restricted `LIVE` only when live start is explicitly allowed and policy is `restricted_live_requires_admin`.
- Missing or invalid runtime config denies runtime start safely.
- Unsupported trading mode denies runtime start safely.
- No broker order placement occurs during startup tests.

## Session-Runtime Binding Store
`RuntimeBindingStore` persists:
- `auth_session_id`
- `runtime_session_id`
- `username`
- `role`
- `runtime_status`
- `started_at`
- `stopped_at`
- `stop_reason`
- `cleanup_status`
- `runtime_policy`
- `selected_symbols`
- `trading_mode`
- `config_updated`

Sensitive fields are defensively masked during serialization.

## Server Integration
`server.py` now builds:
- runtime binding config from `runtime_binding.*` settings
- runtime binding store
- controlled runtime adapter

Login flow now:
1. Authenticates user.
2. Creates normal runtime session metadata.
3. Creates local auth session token/cookie from Phase 7.
4. Builds `RuntimeStartupRequest`.
5. Logs `RUNTIME_START_REQUESTED`.
6. Calls `ControlledRuntimeAdapter` only when runtime binding is enabled and start-after-login is allowed.
7. Returns runtime binding result in login response.

## Runtime Endpoints Added
- `GET /api/auth/runtime-status`
- `POST /api/auth/runtime-stop`

`/api/auth/runtime-status` returns auth validity, runtime-bound state, runtime status, trading mode, selected symbols, cleanup status, developer-flow preservation, and explicitly does not make broker/order calls.

`/api/auth/runtime-stop` requires a valid auth session, stops only that user-owned runtime binding, uses graceful stop semantics first, and updates runtime binding status.

## YAML-Compatible Runtime Binding Settings
Supported settings:

```yaml
runtime_binding:
  enabled: false
  start_after_login: false
  allowed_modes: ["PAPER"]
  default_mode: "PAPER"
  selected_symbols: ["NIFTY", "BANKNIFTY"]
  allow_live_start: false
  require_admin_for_live: true
  force_paper_for_trader: true
  stop_on_logout: true
  graceful_stop_timeout_seconds: 10
  policy: "disabled"
  binding_store_path: "data/auth/runtime_bindings.json"
```

## Audit Events Added / Wired
- `RUNTIME_START_REQUESTED`
- `RUNTIME_START_DENIED`
- `RUNTIME_START_ALLOWED`
- `RUNTIME_BOUND_TO_AUTH_SESSION`
- `RUNTIME_STATUS_CHECKED`
- `RUNTIME_STOP_REQUESTED`
- `RUNTIME_STOPPED`
- `RUNTIME_STOP_FAILED`
- `RUNTIME_UNBOUND_FROM_AUTH_SESSION`

## Developer Compatibility
Old developer dashboard flow remains intact when:
- `dashboard_auth.enabled=false`, or
- `dashboard_auth.require_auth_for_dashboard=false`, or
- `runtime_binding.enabled=false`.

No old VS Code profile was modified. No login/RBAC is forced onto existing developer profiles.

## Safety Preservation
- `.vscode/launch.json` was preserved exactly.
- No new VS Code launch profile was added.
- No fake/dummy users or credentials were added.
- No real broker/Telegram secrets were committed.
- No broker/Kite call was added to auth/admin/runtime-binding modules.
- No LIVE order path was executed in tests.
- No risk gate was bypassed.
- NIFTY/BANKNIFTY scope remains unchanged.
- YAML config preference remains unchanged.
- Phase 3 page registry preserved.
- Phase 4 Decision Truth UX preserved.
- Phase 5 login/RBAC/session foundation preserved.
- Phase 6 role-aware navigation/admin UX preserved.
- Phase 7 local auth session persistence preserved.

## Test Commands Run

### Phase 8 targeted
```bash
PYTHONPATH=. pytest -q tests/test_phase8_runtime_binding.py
```
Result:
```text
11 passed in 1.06s
```

### Full safe regression
```bash
PYTHONPATH=. pytest -q tests/test_phase1a_decision_truth_telemetry.py tests/test_phase1b_executable_pricing_truth.py tests/test_phase1c_expiry_strike_optimizer.py tests/test_phase1d_tradable_late_entry.py tests/test_phase1e_spread_value_exit_truth.py tests/test_phase1f_backtest_truth_loss_attribution.py tests/test_phase2_dashboard_decision_truth_integration.py tests/test_phase3_dashboard_page_registry.py tests/test_phase4_decision_truth_ux_polish.py tests/test_phase5_login_rbac_runtime.py tests/test_phase6_role_navigation_admin_ux.py tests/test_phase7_local_auth_hardening.py tests/test_phase8_runtime_binding.py tests/test_v11_28_25_loss_prevention_hardening.py tests/test_v11_28_29_desk_grade_strategy_execution_proof.py tests/test_v11_28_32_professional_pop_ev_scenario_dashboard.py tests/test_v11_28_36_strategy_factory_2.py tests/test_patch85_backtest_result_trade_details.py tests/test_patch80_parallel_fast_scan.py
```
Result:
```text
137 passed in 4.53s
```

### Compile validation
```bash
python -m compileall -q optionedge_ai tests/test_phase8_runtime_binding.py
```
Result: passed.

## Launch Profile Preservation
`.vscode/launch.json` SHA-256 remained:

```text
301472dc36530d64a82b6e4675083e5a973f203d3fabec868cfdbc588279dc8f
```

## Failed Tests / Root Cause
One local Phase 8 test initially used positional arguments for `LocalAuthSessionStore.create_session_token()` even though the Phase 7 API requires keyword arguments. Root cause: test mismatch, not implementation bug. The test was corrected to use keyword arguments. Final targeted and full regression suites passed.

## Remaining Limitations
- `ControlledRuntimeAdapter` is still a safe foundation; it does not yet start the real production runtime process.
- Runtime binding uses metadata/session binding only until a supervised runtime launcher is explicitly implemented.
- LIVE runtime remains blocked unless explicitly enabled with restricted admin policy.
- Secrets vaulting is not implemented yet; it belongs to Phase 9.
- Credential UX hardening for broker/Telegram is not implemented yet; it belongs to Phase 9.

## Next Phase Recommendation
Phase 9 should implement Config Secrets Vault + Broker/Telegram Credential UX Hardening so credentials are not stored directly in plain YAML and admin UX can manage masked/validated broker and Telegram credentials safely.
