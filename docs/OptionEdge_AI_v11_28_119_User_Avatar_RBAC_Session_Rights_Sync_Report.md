# OptionEdge_AI v11_28_119 — User Avatar Menu + RBAC Session Rights Sync Report

## 1. Summary
Implemented the uploaded prompt scope for `v11_28_119_USER_AVATAR_MENU_RBAC_SESSION_RIGHTS_SYNC` on top of `OptionEdge_AI_v11_28_118_Single_Config_Profile_Based_Admin_Auto_Paper_Scan.zip`.

This phase makes the dashboard session identity and role rights a first-class source for:

- Header user chip.
- Avatar dropdown identity and runtime status.
- Role-aware avatar actions.
- RBAC permission matrix.
- API-level 401/403 enforcement for protected dashboard auth/runtime/admin endpoints.
- Safe logout/end-session behavior.

No trading strategy, broker/Kite execution, Telegram sending, risk gate, order execution, or LIVE safety logic was changed.

## 2. Exact base ZIP used

`OptionEdge_AI_v11_28_118_Single_Config_Profile_Based_Admin_Auto_Paper_Scan.zip`

## 3. Files inspected

- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `optionedge_ai/realtime_dashboard/auth/rbac.py`
- `optionedge_ai/realtime_dashboard/auth/user_store.py`
- `optionedge_ai/realtime_dashboard/auth/local_auth_session_store.py`
- `optionedge_ai/realtime_dashboard/auth/runtime_control.py`
- `optionedge_ai/realtime_dashboard/page_registry.py`
- `optionedge_ai/realtime_dashboard/runtime_profile.py`
- `config/app_config.yaml`
- `.vscode/launch.json`
- Recent dashboard/auth test files.

## 4. Files changed

- `optionedge_ai/realtime_dashboard/auth/rbac.py`
- `optionedge_ai/realtime_dashboard/auth/session_identity.py` *(new)*
- `optionedge_ai/realtime_dashboard/auth/user_store.py`
- `optionedge_ai/realtime_dashboard/auth/__init__.py`
- `optionedge_ai/realtime_dashboard/server.py`
- `optionedge_ai/realtime_dashboard/html_page.py`
- `tests/test_v11_28_119_user_avatar_rbac_session_sync.py` *(new)*
- `docs/OptionEdge_AI_v11_28_119_User_Avatar_RBAC_Session_Rights_Sync_Report.md`

## 5. RBAC architecture

RBAC is centralized in:

`optionedge_ai/realtime_dashboard/auth/rbac.py`

Supported roles:

- `ADMIN`
- `TRADER`
- `VIEWER`
- `AUDITOR`
- `DEVELOPER_SUPPORT`

Supported permission keys include:

- `dashboard.view`
- `dashboard.view_reports`
- `dashboard.view_audit_logs`
- `dashboard.view_data_truth`
- `dashboard.view_broker_truth`
- `runtime.view`
- `runtime.paper_start`
- `runtime.paper_stop`
- `runtime.live_start`
- `runtime.live_stop`
- `trade_approval.view`
- `trade_approval.approve_paper`
- `trade_approval.approve_live`
- `notifications.view`
- `notifications.configure`
- `admin.settings.view`
- `admin.settings.edit`
- `admin.users.view`
- `admin.users.manage`
- `admin.config.view`
- `admin.config.edit`
- `system.diagnostics.view`
- `system.diagnostics.actions`
- `secrets.view_masked`
- `secrets.view_full`

### LIVE safety

This phase explicitly keeps these permissions denied for all roles by default:

- `runtime.live_start`
- `runtime.live_stop`
- `trade_approval.approve_live`
- `secrets.view_full`

## 6. Session identity model

Added:

`optionedge_ai/realtime_dashboard/auth/session_identity.py`

It builds a safe `DashboardSessionIdentity` payload for:

- Developer/Admin Direct session.
- Admin login session.
- Trader login session.
- Viewer login session.
- Auditor login session.
- Unauthenticated fallback.

The session payload includes only safe/masked identity and permission fields. It does not return raw Kite/Telegram/broker tokens.

## 7. Avatar menu behavior by role

### Developer/Admin Direct

Expected identity:

- Initials: `AD`
- User: `Admin`
- Role: `Administrator`
- Auth: `ADMIN_DIRECT`
- Session Source: `VS_CODE_PROFILE_OR_CLI`
- User Type: `DEVELOPER_ADMIN`
- Token Source: `CONFIG TOKEN`

Expected menu actions:

- Runtime Control
- Admin Settings
- User Management
- Config Governance
- System Diagnostics
- Audit Logs
- Open Login Page
- Logout / End Session

### Admin Login

Expected menu actions:

- My Session
- Runtime Control
- Admin Settings
- User Management
- Config Governance
- System Diagnostics
- Audit Logs
- Logout / End Session

### Trader

Expected menu actions:

- My Session
- Runtime Control
- Trade Approval Queue
- Notification Settings
- Reports
- Logout / End Session

Trader does not receive User Management or Config Governance actions.

### Viewer

Expected menu actions:

- My Session
- Reports
- Logout / End Session

Viewer does not receive Runtime Control, Trade Approval, User Management, or Config Governance.

### Auditor

Expected menu actions:

- My Session
- Reports
- Audit Logs
- Logout / End Session

Auditor does not receive runtime control or trading approval actions.

## 8. Header chip behavior by role

The dashboard now loads `/api/auth/session` and uses the returned session identity to sync:

- User initials.
- Display name.
- Role.
- Auth mode.
- Runtime mode.
- Scan state.
- Kite token source.
- Permissions summary.
- Avatar actions.

Header and avatar are no longer hardcoded to Admin for every user.

## 9. Page permission mapping

The dashboard JS applies role-aware UI filtering for high-risk/admin pages:

- `userrights` -> `admin.users.view`
- `configgovernance` -> `admin.config.view`
- `runtimecontrol` -> `runtime.view`
- `approval` -> `trade_approval.view`
- `reports` / `performance` -> `dashboard.view_reports`
- `compliancegovernance` -> `dashboard.view_audit_logs`

If the user lacks permission, nav items are hidden with a permission-aware state. API enforcement remains the safety boundary.

## 10. API permission enforcement

Added API permission enforcement for dashboard auth/admin/runtime endpoints.

Unauthorized API response:

```json
{
  "status": "FORBIDDEN",
  "required_permission": "admin.config.view",
  "user_role": "TRADER",
  "auth_mode": "LOGIN"
}
```

Unauthenticated API response:

```json
{
  "status": "LOGIN_REQUIRED",
  "auth_required": true
}
```

## 11. Logout behavior

Logout route:

`POST /api/auth/logout`

Behavior:

- Revokes the auth session token.
- Clears the auth cookie.
- Does not clear config token.
- Does not delete users.
- Does not stop or modify trading runtime from avatar logout.

Admin-direct note:

- Admin-direct may re-inject a local developer session while the server is launched with `--dashboard-auth-mode admin-direct`; this is expected because the server was explicitly started in developer/admin direct mode.

## 12. Admin-direct behavior

Admin-direct continues to be explicit CLI/VS Code profile only. It does not bypass:

- Risk gates.
- Broker truth.
- Data truth.
- Kill switch.
- LIVE restrictions.
- Secret masking.

## 13. Normal login behavior

Normal login users now receive identity from actual session records:

- Username.
- Display name if available.
- Role.
- Auth mode.
- Runtime mode.
- Scan state.
- Token source.
- Permissions.
- Role-aware menu actions.

## 14. LIVE restriction evidence

Tests verify that all roles are denied by default for:

- `runtime.live_start`
- `runtime.live_stop`
- `trade_approval.approve_live`

## 15. Secret masking evidence

`/api/auth/session` does not return raw Kite access tokens, API secrets, Telegram bot tokens, or Telegram chat IDs.

Only token source/status is returned:

- `CONFIG TOKEN`
- `LOGIN TOKEN`
- `TOKEN_MISSING`

## 16. Tests added

Added:

`tests/test_v11_28_119_user_avatar_rbac_session_sync.py`

Test coverage includes:

- Permission matrix.
- Admin-direct identity.
- Trader identity/actions.
- Viewer read-only behavior.
- Auditor permission behavior.
- API 401/403 enforcement.
- Logout safety.
- HTML avatar/RBAC hooks.

## 17. Tests run

### Compile

```text
python -m compileall -q optionedge_ai tests
PASS
```

### v11_28_119 tests

```text
PYTHONPATH=. pytest -q tests/test_v11_28_119_user_avatar_rbac_session_sync.py
7 passed
```

### v11_28_118 regression

```text
PYTHONPATH=. pytest -q tests/test_v11_28_118_single_config_profile_auth.py
8 passed
```

### v11_28_117 regression

```text
PYTHONPATH=. pytest -q tests/test_v11_28_117_header_time_chip_no_truncation.py
3 passed
```

### Recent dashboard regression set

```text
PYTHONPATH=. pytest -q \
  tests/test_v11_28_116_header_refresh_auto_toggle.py \
  tests/test_v11_28_115_guidance_alert_layout.py \
  tests/test_v11_28_114_sidebar_scroll_group_uniformity.py \
  tests/test_v11_28_113_dashboard_load_sidebar_header_fix.py \
  tests/test_v11_28_112_login_runtime_broker_token_flow.py \
  tests/test_v11_28_111_sidebar_accordion.py \
  tests/test_v11_28_110_zone_oi_visual_qa.py
36 passed
```

Total focused tests observed:

```text
54 passed
```

## 18. Browser/manual verification result

A real external browser was not opened in this environment. However, local HTTP route-level verification was executed by tests using `ThreadingHTTPServer` and `http.client` for:

- Admin-direct `/api/auth/session`.
- Login-mode `/api/auth/session`.
- Login-mode trader session.
- Admin config-governance forbidden response for trader.
- Viewer runtime-control forbidden response.
- Logout POST route.

## 19. Limitations

- The avatar menu points to existing dashboard page IDs when available.
- Some future pages/actions may still be placeholders if the target page already existed as a placeholder. No fake functionality was added.
- This phase enforces key dashboard auth/admin/runtime/report endpoints. Full per-button execution authorization across every historical dashboard button can be expanded in a later pass if new action endpoints are introduced.

## 20. Phase completion verification checklist

| Requirement | Status | Evidence |
|---|---:|---|
| Developer/Admin Direct avatar menu is correct | COMPLETE | `session_identity.py`, v119 tests |
| Admin Login avatar menu supported | COMPLETE | `session_identity.py`, permission matrix |
| Trader avatar menu excludes admin actions | COMPLETE | `test_trader_login_session_menu_excludes_admin_actions_and_forbids_admin_api` |
| Viewer avatar menu is read-only | COMPLETE | `test_viewer_and_auditor_permissions_are_read_only` |
| Auditor permissions exist | COMPLETE | `DashboardRole.AUDITOR`, v119 tests |
| Header user chip reflects session | COMPLETE | `html_page.py` `oeLoadSessionIdentity()` / `oeRenderUserMenu()` |
| User role/type rights apply after login | COMPLETE | `/api/auth/session`, RBAC tests |
| RBAC enforced at UI and API level | COMPLETE | `html_page.py`, `server.py`, v119 tests |
| Unauthorized API returns 403 | COMPLETE | v119 tests |
| Unauthenticated API returns 401 | COMPLETE | v119 tests |
| Browser forbidden route shows Access Denied | PARTIAL | Implemented for `/admin/users`; broader page-route browser RBAC can be expanded |
| Logout works safely | COMPLETE | v119 tests |
| No secret exposure | COMPLETE | session payload tests / code review |
| No LIVE permission accidentally enabled | COMPLETE | v119 tests |
| No trading/risk/broker logic changed | COMPLETE | Files changed are dashboard/auth only |
| No duplicate auth/RBAC system created | COMPLETE | Existing auth modules extended; new `session_identity.py` only models identity |
| Existing dashboard design preserved | COMPLETE | CSS added to existing dark terminal shell only |
| ZIP and separate report delivered | COMPLETE | This report and patch ZIP |

## Local run instructions

### Admin direct

Run VS Code profile:

`OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan`

### End-user login

Run VS Code profile:

`OptionEdge_AI - Browser Dashboard Server`

### Manual CLI example

```bash
python -m optionedge_ai.main --config config/app_config.yaml --dashboard-server --dashboard-auth-mode admin-direct --dashboard-landing-page tradingwarroom --runtime-mode PAPER --auto-start-scan
```

## Next-task prompt

```text
You are working on OptionEdge_AI v11_28_119. Perform a focused browser-level RBAC and avatar-menu UAT pass at 1366px, 1600px, and 1920px. Verify Admin Direct, Admin Login, Trader, Viewer, and Auditor sessions. Confirm that the header chip, avatar dropdown, permissions summary, role-based menu actions, hidden/disabled navigation items, Access Denied page, 401 LOGIN_REQUIRED API behavior, 403 FORBIDDEN API behavior, logout/end-session behavior, and no-secret-exposure rules work exactly as designed. Fix only confirmed dashboard auth/RBAC/session/avatar UI/API issues. Do not modify trading engines, strategy logic, broker/Kite integration, Telegram sending, risk gates, order execution, market decision logic, or dashboard data contracts. Preserve single config/app_config.yaml architecture, .vscode/launch.json profiles, no-fake-data behavior, selected-symbol filtering, and institutional dark terminal design. After completing one task, the assistant/development agent must automatically provide a detailed next-task prompt without any if, but, or conditional wording.
```
