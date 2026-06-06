# OptionEdge_AI v11_28_118 — Single Config + Profile-Based Dashboard Auth + Admin Auto PAPER Scan

## Summary
This patch refactors the dashboard authentication/runtime startup approach to use one active YAML source of truth: `config/app_config.yaml`. Developer/admin direct dashboard behavior is now selected through VS Code/CLI runtime profile arguments, not through a duplicated admin YAML file.

## Exact base ZIP used
`OptionEdge_AI_v11_28_117_Header_Time_Chip_No_Truncation_Fix.zip`

## Architecture decision
- Active YAML config: `config/app_config.yaml`
- Admin/direct dashboard behavior: selected by CLI/VS Code profile arguments
- Deprecated second full config: `config/app_config_admin_dashboard.yaml`
- Admin/direct mode bypasses dashboard login only; it does not bypass data truth, broker truth, risk gates, kill switch, order safety, LIVE restrictions, or human override.

## Files changed
- `optionedge_ai/main.py`
- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `optionedge_ai/realtime_dashboard/runtime_profile.py`
- `config/app_config.yaml`
- `.vscode/launch.json`
- `tests/test_v11_28_118_single_config_profile_auth.py`
- `tests/test_v11_28_112_login_runtime_broker_token_flow.py`
- `tests/test_phase5_login_rbac_runtime.py`
- `tests/test_phase8_runtime_binding.py`
- Phase launch-hash tests / production readiness expected hash updated to the new preserved launch profile baseline.

## Files removed/deprecated
- Removed active runtime config: `config/app_config_admin_dashboard.yaml`
- Archived reference copy: `docs/deprecated_configs/app_config_admin_dashboard.deprecated.yaml`
- Added deprecation note: `docs/deprecated_configs/README.md`

## VS Code profiles preserved/added
Preserved existing profiles including:
- `OptionEdge_AI - Continuous Paper + Browser Dashboard`
- `OptionEdge_AI - Continuous Paper Mode`
- `OptionEdge_AI - Once`
- `OptionEdge_AI - Test Alert`
- `OptionEdge_AI - Validation Dashboard`
- `OptionEdge_AI - Browser Dashboard Server`
- `OptionEdge_AI - Restricted Live Dry Run`
- `OptionEdge_AI - Refresh Zerodha Instruments`
- `OptionEdge_AI - Refresh External Context`

Updated end-user dashboard profile:
```json
"OptionEdge_AI - Browser Dashboard Server"
```
Args:
```text
--config config/app_config.yaml
--dashboard-server
--dashboard-auth-mode login
--dashboard-landing-page tradingwarroom
--runtime-mode PAPER
```

Added developer/admin profile:
```json
"OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan"
```
Args:
```text
--config config/app_config.yaml
--dashboard-server
--dashboard-auth-mode admin-direct
--dashboard-landing-page tradingwarroom
--runtime-mode PAPER
--auto-start-scan
```

## CLI args added
- `--dashboard-auth-mode login/admin-direct/disabled`
- `--dashboard-landing-page <page_id>`
- `--runtime-mode PAPER/LIVE`
- `--auto-start-scan`

## Config keys added/updated
Added safe defaults under `config/app_config.yaml` without removing existing risk/safety/broker/Telegram sections:
```yaml
dashboard_auth:
  enabled: true
  allow_admin_direct_profile: true
  default_mode: login
  session_timeout_minutes: 480

runtime:
  default_mode: PAPER
  auto_start_scan_after_login: false
  auto_start_scan_for_admin_direct: true
  live_auto_start_allowed: false

dashboard:
  default_landing_page: tradingwarroom
```

## Auth route behavior
Login mode:
- Browser `/` or `/dashboard` without session renders the login page.
- API routes without session return JSON `LOGIN_REQUIRED`.
- Login page remains daily-use only: username, password, today’s Kite access code/token.

Admin-direct mode:
- Browser `/` or `/dashboard` renders dashboard directly.
- A local admin session is injected with username `Admin`, role `ADMIN`, source `VS_CODE_PROFILE_OR_CLI`.
- API routes can read admin runtime context without raw login JSON.

## Auto-start scan safety behavior
- Admin-direct + PAPER + `--auto-start-scan` creates a safe controlled runtime binding request with status `AUTO_PAPER_REQUESTED`.
- The current dashboard runtime control layer still does not launch raw `main.py` from browser context. This is intentional and safe.
- Login mode does not auto-start scan.

## LIVE auto-start block evidence
`build_dashboard_runtime_profile(... auth_mode=admin-direct, runtime_mode=LIVE, auto_start_scan=True)` returns:
```text
scan_status = BLOCKED
auto_start_allowed = false
auto_start_blocked_reason = AUTO_START_BLOCKED_FOR_LIVE
```

## Header chip evidence
Top header now includes runtime-aware chips:
- `AUTH`
- `SCAN`
- `KITE`
- existing `MODE`, `DATA`, `BROKER`, `REFRESH`, `TIME`

The runtime profile is injected through `window.OPTIONEDGE_RUNTIME_PROFILE`; no duplicated HTML template or second dashboard server was added.

## Tests added
- `tests/test_v11_28_118_single_config_profile_auth.py`

Coverage includes:
- single config enforcement
- deprecated admin config archive
- VS Code profile preservation
- CLI arg exposure
- admin PAPER auto-start request
- LIVE auto-start block
- login route HTML vs API JSON behavior
- admin-direct route dashboard rendering
- header runtime chips

## Tests run
PASS:
```text
python -m compileall -q optionedge_ai tests
```

PASS:
```text
PYTHONPATH=. pytest -q tests/test_v11_28_118_single_config_profile_auth.py
8 passed
```

PASS focused dashboard/auth regression:
```text
PYTHONPATH=. pytest -q \
  tests/test_v11_28_118_single_config_profile_auth.py \
  tests/test_v11_28_112_login_runtime_broker_token_flow.py \
  tests/test_v11_28_117_header_time_chip_no_truncation.py \
  tests/test_v11_28_116_header_refresh_auto_toggle.py \
  tests/test_v11_28_115_guidance_alert_layout.py \
  tests/test_v11_28_114_sidebar_scroll_group_uniformity.py \
  tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py \
  tests/test_v11_28_111_sidebar_accordion.py \
  tests/test_v11_28_110_zone_oi_visual_qa.py \
  tests/test_v11_28_109_zone_oi_dashboard_visibility.py \
  tests/test_v11_28_108_sidebar_header_login_ux_recovery.py
58 passed
```

PASS runtime/auth regression:
```text
PYTHONPATH=. pytest -q \
  tests/test_phase5_login_rbac_runtime.py \
  tests/test_phase8_runtime_binding.py \
  tests/test_phase10_runtime_control_panel.py \
  tests/test_v11_28_106_runtime_controlled_live_wiring.py
35 passed
```

Full-suite check was attempted with `PYTHONPATH=. pytest -q -x`; it stopped at a pre-existing/non-scope optimizer assertion:
```text
tests/test_phase1c_expiry_strike_optimizer.py::test_zero_bid_missing_ask_wide_spread_and_weak_depth_rejections_recorded
Expected ZERO_BID or DATA_UNSAFE in rejection reasons, actual reasons included EXECUTABLE_PRICE_MISSING / BID_ASK_SPREAD_TOO_WIDE / LEG_NOT_EXECUTABLE.
```
This was not changed in this patch because the phase scope explicitly prohibits strategy/optimizer/trading logic changes.

## Limitations
- Admin-direct PAPER auto-start records a safe runtime binding request (`AUTO_PAPER_REQUESTED`), but it does not launch raw `main.py` or place broker orders from dashboard context.
- Actual scan process startup remains governed by the existing runtime control architecture and should be wired only through a future safe control-plane phase if needed.
- Full test suite has a non-scope optimizer assertion failure unrelated to this dashboard auth/config refactor.

## Local run instructions
End-user login dashboard:
```text
Run VS Code profile:
OptionEdge_AI - Browser Dashboard Server
```

Developer/admin direct dashboard:
```text
Run VS Code profile:
OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan
```

Manual CLI example:
```text
python -m optionedge_ai.main --config config/app_config.yaml --dashboard-server --dashboard-auth-mode admin-direct --dashboard-landing-page tradingwarroom --runtime-mode PAPER --auto-start-scan
```

## Phase completion verification checklist
| Requirement | Status | Evidence |
|---|---:|---|
| Only `config/app_config.yaml` active | COMPLETE | `config/app_config.yaml`, no active `config/app_config_admin_dashboard.yaml` |
| Old admin config not used by runtime/launch | COMPLETE | `.vscode/launch.json`, `tests/test_v11_28_118_single_config_profile_auth.py` |
| Old admin config archived | COMPLETE | `docs/deprecated_configs/app_config_admin_dashboard.deprecated.yaml` |
| CLI args added | COMPLETE | `optionedge_ai/main.py` |
| Login mode renders login page | COMPLETE | route test in `test_v11_28_118_single_config_profile_auth.py` |
| Login mode API returns JSON | COMPLETE | route test in `test_v11_28_118_single_config_profile_auth.py` |
| Admin-direct renders dashboard | COMPLETE | route test in `test_v11_28_118_single_config_profile_auth.py` |
| Admin session injected | COMPLETE | `optionedge_ai/realtime_dashboard/server.py` |
| Admin PAPER auto-start request | COMPLETE | `runtime_profile.py`, runtime status test |
| LIVE auto-start blocked | COMPLETE | `runtime_profile.py`, `AUTO_START_BLOCKED_FOR_LIVE` test |
| Header auth/mode/scan/kite status | COMPLETE | `html_page.py`, header chip test |
| Existing VS Code profiles preserved | COMPLETE | `.vscode/launch.json`, tests |
| No broker/Kite/order/Telegram calls during tests | COMPLETE | tests use route/render/runtime helpers only |
| No trading strategy/risk logic changed | COMPLETE | changed files are dashboard/auth/config/test/docs only |
| Full suite clean | PARTIAL | stopped at non-scope optimizer assertion |

## Next-task prompt
You are working on OptionEdge_AI v11_28_118. Perform a focused runtime-control wiring audit for the admin-direct AUTO PAPER scan flow. Verify whether the existing runtime control plane can safely start the real PAPER market scan process without launching raw main.py from browser code, without broker order calls, and without bypassing data truth, broker truth, risk gates, kill switch, or manual override. If safe integration already exists, wire the admin-direct `AUTO_PAPER_REQUESTED` state to the existing controlled PAPER scan starter and show `SCAN: RUNNING` only after verified control-plane acknowledgment. If no safe starter exists, keep `AUTO_PAPER_REQUESTED / CONTROL_NOT_WIRED`, add a dashboard explanation card, and create tests proving LIVE remains blocked. Do not modify strategy logic, broker/Kite order execution, Telegram sending, risk gates, or market decision logic. Preserve `config/app_config.yaml` as the only active YAML source, preserve all VS Code profiles, preserve no-fake-data behavior, and keep the institutional dark terminal design. After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
