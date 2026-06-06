"""Safe dashboard session identity and avatar/RBAC payloads.

This module is dashboard-auth only. It does not import broker/Kite/order modules.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any

from .rbac import normalize_role, permissions_for_role, permission_summary, role_display_name


def initials_for(display_name: str, username: str = "") -> str:
    source = (display_name or username or "User").strip()
    parts = [p for p in source.replace("_", " ").replace("-", " ").split() if p]
    if not parts:
        return "US"
    if len(parts) == 1:
        return (parts[0][:2] or "US").upper()
    return (parts[0][0] + parts[-1][0]).upper()


@dataclass(frozen=True)
class DashboardSessionIdentity:
    authenticated: bool
    username: str = ""
    display_name: str = ""
    role: str = "Viewer"
    role_code: str = "VIEWER"
    user_type: str = "VIEWER"
    auth_mode: str = "LOGIN"
    session_source: str = "LOGIN_SESSION"
    runtime_mode: str = "PAPER"
    scan_state: str = "STOPPED"
    token_source: str = "CONFIG TOKEN"
    initials: str = "US"
    is_local_developer_session: bool = False
    permissions: list[str] = field(default_factory=list)
    permission_summary: dict[str, bool] = field(default_factory=dict)
    avatar_actions: list[dict[str, Any]] = field(default_factory=list)
    last_refresh: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _action(label: str, permission: str = "", page: str = "", href: str = "", enabled: bool = True) -> dict[str, Any]:
    return {"label": label, "permission": permission, "page": page, "href": href, "enabled": bool(enabled)}


def avatar_actions_for(role_code: str, *, admin_direct: bool = False) -> list[dict[str, Any]]:
    role = normalize_role(role_code)
    perms = permissions_for_role(role, admin_direct=admin_direct)
    actions: list[dict[str, Any]] = [_action("My Session", "dashboard.view", "mysession", "", True)]
    if "runtime.view" in perms:
        actions.append(_action("Runtime Control", "runtime.view", "runtimecontrol"))
    if "trade_approval.view" in perms:
        actions.append(_action("Trade Approval Queue", "trade_approval.view", "approval"))
    if "notifications.configure" in perms or "notifications.view" in perms:
        actions.append(_action("Notification Settings", "notifications.configure", "telegramcontrol", enabled="notifications.configure" in perms))
    if "dashboard.view_reports" in perms:
        actions.append(_action("Reports", "dashboard.view_reports", "reports"))
    if "admin.settings.view" in perms:
        actions.append(_action("Admin Settings", "admin.settings.view", "productionreadiness"))
    if "admin.users.view" in perms:
        actions.append(_action("User Management", "admin.users.view", "userrights"))
    if "admin.config.view" in perms:
        actions.append(_action("Config Governance", "admin.config.view", "configgovernance"))
    if "system.diagnostics.view" in perms:
        actions.append(_action("System Diagnostics", "system.diagnostics.view", "productionhealth"))
    if "dashboard.view_audit_logs" in perms:
        actions.append(_action("Audit Logs", "dashboard.view_audit_logs", "compliancegovernance"))
    if admin_direct:
        actions.append(_action("Open Login Page", "dashboard.view", "", "/login"))
    actions.append(_action("Logout / End Session", "dashboard.view", "", "/api/auth/logout"))
    return actions


def build_dashboard_session_identity(
    *,
    record: Any | None,
    runtime_profile: Any,
    user: Any | None = None,
    runtime_status: str = "",
    admin_direct: bool = False,
) -> DashboardSessionIdentity:
    rp = runtime_profile.to_public_dict() if hasattr(runtime_profile, "to_public_dict") else dict(runtime_profile or {})
    if admin_direct:
        role_code = "ADMIN"
        display_name = "Admin"
        username = "Admin"
        user_type = "DEVELOPER_ADMIN"
        auth_mode = "ADMIN_DIRECT"
        source = "VS_CODE_PROFILE_OR_CLI"
        token_source = str(rp.get("kite_token_source") or "CONFIG TOKEN")
    elif record is not None:
        role_code = normalize_role(getattr(record, "role", "VIEWER")).value
        display_name = str(getattr(user, "display_name", "") or getattr(record, "username", "") or "User")
        username = str(getattr(record, "username", "") or display_name)
        if role_code == "ADMIN":
            user_type = "ADMIN_LOGIN"
        else:
            user_type = role_code
        auth_mode = "LOGIN"
        source = "LOGIN_SESSION"
        token_source = "LOGIN TOKEN" if str(getattr(record, "auth_session_id", "")) else str(rp.get("kite_token_source") or "CONFIG TOKEN")
    else:
        role_code = "VIEWER"
        display_name = "Guest"
        username = "Guest"
        user_type = "GUEST"
        auth_mode = "LOGIN"
        source = "UNAUTHENTICATED"
        token_source = str(rp.get("kite_token_source") or "TOKEN_MISSING")
    perms = permissions_for_role(role_code, admin_direct=admin_direct)
    scan_state = str(runtime_status or rp.get("scan_status") or "STOPPED").upper()
    return DashboardSessionIdentity(
        authenticated=bool(record or admin_direct),
        username=username,
        display_name=display_name,
        role=role_display_name(role_code),
        role_code=role_code,
        user_type=user_type,
        auth_mode=auth_mode,
        session_source=source,
        runtime_mode=str(rp.get("runtime_mode") or "PAPER").upper(),
        scan_state=scan_state,
        token_source=token_source,
        initials=initials_for(display_name, username),
        is_local_developer_session=bool(admin_direct),
        permissions=sorted(perms),
        permission_summary=permission_summary(role_code, admin_direct=admin_direct),
        avatar_actions=avatar_actions_for(role_code, admin_direct=admin_direct),
    )
