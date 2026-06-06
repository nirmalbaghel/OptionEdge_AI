# OptionEdge_AI v11_28_112 - Login Runtime Broker Token Flow

## Scope
Targeted dashboard/auth UI and local developer launch-profile patch on top of v11_28_111.

This patch locks the selected login/runtime approach:
- Registration is for static setup only.
- Login is for daily access only.
- Market scan should not start automatically from login unless explicit runtime policy allows it.
- Developer/Admin local dashboard can be opened directly using config-token flow through a VS Code profile.

## User-visible changes

### Login page
- Removed the technical flow text:
  - `After login: config validation → safe YAML update → session runtime manager → market scan control plane → dashboard landing page.`
  - `No raw main.py launch from browser login. Existing developer launch profiles continue to work.`
- Login form now contains only:
  - Username
  - Password
  - Today's Kite Access Code / Access Token
- Removed from login form:
  - Broker selection
  - Telegram Bot Token
  - Telegram Chat ID
  - Kite API Key
  - Kite API Secret
- Added short professional product/tool descriptions on the left side:
  - Decision Transparency
  - Risk-Safe Runtime
  - NSE Options Command Center
  - Read-only dashboard
  - PAPER-first control
  - Audit-ready

### New user registration page
- Registration form now contains static setup fields:
  - Display Name
  - Username
  - Password
  - Confirm Password
  - Broker: Zerodha Kite
  - Default Mode: PAPER / SHADOW
  - Kite API Key
  - Kite API Secret
  - Telegram Bot Token
  - Telegram Chat ID
  - selected_symbols hidden default: NIFTY,BANKNIFTY
- Registration submits through existing `/api/auth/register` JSON flow.
- First admin bootstrap behavior is preserved.
- Static registration values are written through `SafeYamlConfigUpdater` with masking in audit output.

### Logo
- Replaced dashboard logo asset with the uploaded dark glowing logo.
- Login page uses the same uploaded dark glowing logo.
- Existing dashboard embedded base64 logo references were updated to the same uploaded logo.
- Light logo was also copied as `optionedge_logo_light.png` for future light preview usage.

### VS Code profile
Added:

`OptionEdge_AI - ADMIN Direct Dashboard (Config Token)`

Profile behavior:
- Uses `config/app_config_admin_dashboard.yaml`
- Runs module `optionedge_ai.main`
- Args: `--config config/app_config_admin_dashboard.yaml --dashboard-server`
- `justMyCode: false`
- Intended for the owner/developer workflow where access token is already maintained in config.

### Admin direct dashboard config
Added:

`config/app_config_admin_dashboard.yaml`

Key behavior:
- `dashboard_auth.enabled: false`
- `dashboard_auth.require_auth_for_dashboard: false`
- `runtime_binding.enabled: false`
- `runtime_binding.start_after_login: false`
- `runtime_binding.default_mode: PAPER`
- `runtime_binding.selected_symbols: [NIFTY, BANKNIFTY]`

## Files changed
- `optionedge_ai/realtime_dashboard/auth/login_page.py`
- `optionedge_ai/realtime_dashboard/auth/user_store.py`
- `optionedge_ai/realtime_dashboard/auth/safe_config_writer.py`
- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `optionedge_ai/realtime_dashboard/assets/optionedge_logo.png`
- `optionedge_ai/realtime_dashboard/assets/optionedge_logo_light.png`
- `.vscode/launch.json`
- `config/app_config_admin_dashboard.yaml`
- `tests/test_v11_28_112_login_runtime_broker_token_flow.py`
- `docs/OptionEdge_AI_v11_28_112_Login_Runtime_Broker_Token_Flow_Report.md`

## Safety
- Trading engines changed: NO
- Strategy logic changed: NO
- Broker/Kite integration changed: NO
- Telegram sending changed: NO
- Risk gates changed: NO
- Order execution changed: NO
- Fake runtime data added: NO
- Existing launch profiles removed: NO

## Tests run

```text
python -m compileall -q optionedge_ai tests
PASS

PYTHONPATH=. pytest -q tests/test_v11_28_112_login_runtime_broker_token_flow.py
4 passed

PYTHONPATH=. pytest -q tests/test_v11_28_111_sidebar_accordion.py tests/test_v11_28_108_sidebar_header_login_ux_recovery.py tests/test_v11_28_109_zone_oi_dashboard_visibility.py
15 passed

PYTHONPATH=. pytest -q tests/test_v11_28_112_login_runtime_broker_token_flow.py tests/test_v11_28_111_sidebar_accordion.py tests/test_v11_28_110_zone_oi_visual_qa.py
20 passed
```

## Completion verification

| Requirement | Status | Evidence |
|---|---|---|
| Login page contains only username/password/daily access token | COMPLETE | `login_page.py`, `test_v11_28_112_login_runtime_broker_token_flow.py` |
| Broker/Telegram/Kite API setup moved to registration | COMPLETE | `login_page.py`, server registration handling |
| Remove raw technical flow text from login UI | COMPLETE | `test_login_page_daily_fields_only_and_registration_static_setup` |
| Use uploaded logo consistently | COMPLETE | asset replacement + embedded HTML logo update |
| Add ADMIN direct dashboard VS Code profile | COMPLETE | `.vscode/launch.json` |
| Preserve existing VS Code profiles | COMPLETE | launch profile test |
| Add direct dashboard config | COMPLETE | `config/app_config_admin_dashboard.yaml` |
| Do not change trading logic | COMPLETE | changed files limited to dashboard/auth/config/profile/tests/docs/assets |
| Keep scan manual/safe by default | COMPLETE | `runtime_binding.start_after_login: false` in admin dashboard config; login message states no automatic market scan unless policy allows |

## Local verification steps
1. Extract ZIP.
2. For end-user login flow, run normal dashboard profile and open `/login`.
3. Login form should show only username/password/today's token.
4. Switch to New User Registration; static fields should appear there.
5. For owner/developer direct dashboard, use VS Code profile `OptionEdge_AI - ADMIN Direct Dashboard (Config Token)`.
6. Dashboard should open directly with config-token flow, without requiring login.
