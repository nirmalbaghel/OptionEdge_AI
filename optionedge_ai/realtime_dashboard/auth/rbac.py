"""Role-based access-control model for OptionEdge_AI dashboard.

Dashboard-only RBAC.  This module has no broker/Kite/order-execution imports
and cannot start trading flows.  It is the single permission source for the
header/avatar menu, page visibility and API authorization checks.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Iterable


class DashboardRole(str, Enum):
    ADMIN = "ADMIN"
    TRADER = "TRADER"
    VIEWER = "VIEWER"
    AUDITOR = "AUDITOR"
    DEVELOPER_SUPPORT = "DEVELOPER_SUPPORT"


@dataclass(frozen=True)
class RoleCapabilities:
    role: DashboardRole
    dashboard_access: bool
    paper_trading: bool
    live_permission: bool
    trade_approval: bool
    config_update: bool
    user_management: bool
    audit_log_access: bool
    diagnostics_access: bool
    kill_switch: bool
    risk_settings: bool
    description: str


PERMISSIONS: tuple[str, ...] = (
    "dashboard.view", "dashboard.view_all_pages", "dashboard.view_reports",
    "dashboard.view_audit_logs", "dashboard.view_data_truth", "dashboard.view_broker_truth",
    "runtime.view", "runtime.paper_start", "runtime.paper_stop", "runtime.live_view",
    "runtime.live_start", "runtime.live_stop", "trade_approval.view",
    "trade_approval.approve_paper", "trade_approval.approve_live", "notifications.view",
    "notifications.configure", "admin.settings.view", "admin.settings.edit",
    "admin.users.view", "admin.users.manage", "admin.config.view", "admin.config.edit",
    "system.diagnostics.view", "system.diagnostics.actions", "secrets.view_masked",
    "secrets.view_full",
)

_PERMISSION_MATRIX: dict[DashboardRole, set[str]] = {
    DashboardRole.ADMIN: {
        "dashboard.view", "dashboard.view_all_pages", "dashboard.view_reports",
        "dashboard.view_audit_logs", "dashboard.view_data_truth", "dashboard.view_broker_truth",
        "runtime.view", "runtime.paper_start", "runtime.paper_stop", "runtime.live_view",
        "trade_approval.view", "trade_approval.approve_paper", "notifications.view",
        "notifications.configure", "admin.settings.view", "admin.settings.edit",
        "admin.users.view", "admin.users.manage", "admin.config.view", "admin.config.edit",
        "system.diagnostics.view", "system.diagnostics.actions", "secrets.view_masked",
    },
    DashboardRole.TRADER: {
        "dashboard.view", "dashboard.view_reports", "dashboard.view_data_truth",
        "dashboard.view_broker_truth", "runtime.view", "runtime.paper_start",
        "runtime.paper_stop", "trade_approval.view", "trade_approval.approve_paper",
        "notifications.view", "notifications.configure", "secrets.view_masked",
    },
    DashboardRole.VIEWER: {
        "dashboard.view", "dashboard.view_reports", "notifications.view",
    },
    DashboardRole.AUDITOR: {
        "dashboard.view", "dashboard.view_reports", "dashboard.view_audit_logs",
        "dashboard.view_data_truth", "dashboard.view_broker_truth", "notifications.view",
    },
    DashboardRole.DEVELOPER_SUPPORT: {
        "dashboard.view", "dashboard.view_reports", "dashboard.view_audit_logs",
        "dashboard.view_data_truth", "dashboard.view_broker_truth", "runtime.view",
        "system.diagnostics.view", "system.diagnostics.actions", "secrets.view_masked",
    },
}
# LIVE-sensitive permissions stay denied by default for every role in v11_28_119.
for _perms in _PERMISSION_MATRIX.values():
    _perms.discard("runtime.live_start")
    _perms.discard("runtime.live_stop")
    _perms.discard("trade_approval.approve_live")
    _perms.discard("secrets.view_full")

ROLE_CAPABILITIES: dict[DashboardRole, RoleCapabilities] = {
    DashboardRole.ADMIN: RoleCapabilities(DashboardRole.ADMIN, True, True, False, True, True, True, True, True, False, True, "Administrative dashboard access with PAPER runtime control, user management and config governance. LIVE start remains denied by default."),
    DashboardRole.TRADER: RoleCapabilities(DashboardRole.TRADER, True, True, False, True, False, False, False, False, False, False, "Trading workflow access for PAPER runtime control, trade approval queue and reports. Admin/config/LIVE permissions are denied."),
    DashboardRole.VIEWER: RoleCapabilities(DashboardRole.VIEWER, True, False, False, False, False, False, False, False, False, False, "Read-only dashboard and reports access."),
    DashboardRole.AUDITOR: RoleCapabilities(DashboardRole.AUDITOR, True, False, False, False, False, False, True, False, False, False, "Read-only audit, reports, Data Truth and Broker Truth access."),
    DashboardRole.DEVELOPER_SUPPORT: RoleCapabilities(DashboardRole.DEVELOPER_SUPPORT, True, False, False, False, False, False, True, True, False, False, "Diagnostics/support access with audit and system diagnostics. No trading permission by default."),
}

_ACTION_MAP = {
    "dashboard:view": "dashboard.view",
    "paper:trade": "runtime.paper_start",
    "live:trade": "runtime.live_start",
    "trade:approve": "trade_approval.approve_paper",
    "config:update": "admin.config.edit",
    "users:manage": "admin.users.manage",
    "audit:view": "dashboard.view_audit_logs",
    "diagnostics:view": "system.diagnostics.view",
    "kill_switch:use": "system.diagnostics.actions",
    "risk_settings:update": "admin.settings.edit",
}


def normalize_role(role: str | DashboardRole | None) -> DashboardRole:
    if isinstance(role, DashboardRole):
        return role
    value = str(role or "VIEWER").strip().upper().replace("-", "_").replace("/", "_").replace(" ", "_")
    aliases = {
        "ADMINISTRATOR": DashboardRole.ADMIN,
        "ADMIN_LOGIN": DashboardRole.ADMIN,
        "DEVELOPER": DashboardRole.DEVELOPER_SUPPORT,
        "SUPPORT": DashboardRole.DEVELOPER_SUPPORT,
        "DEVELOPER_ADMIN": DashboardRole.ADMIN,
        "ADMIN_DIRECT": DashboardRole.ADMIN,
        "DEVELOPER_SUPPORT": DashboardRole.DEVELOPER_SUPPORT,
        "READ_ONLY": DashboardRole.VIEWER,
    }
    if value in aliases:
        return aliases[value]
    try:
        return DashboardRole(value)
    except ValueError:
        return DashboardRole.VIEWER


def role_display_name(role: str | DashboardRole | None) -> str:
    normalized = normalize_role(role)
    if normalized == DashboardRole.ADMIN:
        return "Administrator"
    return normalized.value.title().replace("_", " ")


def permissions_for_role(role: str | DashboardRole | None, *, admin_direct: bool = False) -> set[str]:
    normalized = DashboardRole.ADMIN if admin_direct else normalize_role(role)
    return set(_PERMISSION_MATRIX.get(normalized, _PERMISSION_MATRIX[DashboardRole.VIEWER]))


def has_permission(role: str | DashboardRole | None, permission: str, *, admin_direct: bool = False) -> bool:
    return permission in permissions_for_role(role, admin_direct=admin_direct)


def missing_permission(role: str | DashboardRole | None, permissions: Iterable[str], *, admin_direct: bool = False) -> str:
    allowed = permissions_for_role(role, admin_direct=admin_direct)
    for perm in permissions:
        if perm not in allowed:
            return perm
    return ""


def permission_summary(role: str | DashboardRole | None, *, admin_direct: bool = False) -> dict[str, bool]:
    allowed = permissions_for_role(role, admin_direct=admin_direct)
    return {
        "admin_access": bool({"admin.settings.view", "admin.users.view", "admin.config.view"} & allowed),
        "runtime_control": bool({"runtime.paper_start", "runtime.paper_stop"} & allowed),
        "trade_approval": "trade_approval.view" in allowed,
        "reports": "dashboard.view_reports" in allowed,
        "audit_logs": "dashboard.view_audit_logs" in allowed,
        "config_governance": "admin.config.view" in allowed,
    }


def is_action_allowed(role: str | DashboardRole | None, action: str) -> bool:
    return has_permission(role, _ACTION_MAP.get(action, action))


def can_access_admin_page(role: str | DashboardRole | None) -> bool:
    return has_permission(role, "admin.users.view")


def role_capability_rows() -> list[dict[str, object]]:
    rows: list[dict[str, object]] = []
    for role, cap in ROLE_CAPABILITIES.items():
        allowed = permissions_for_role(role)
        rows.append({
            "role": role.value,
            "dashboard_access": cap.dashboard_access,
            "paper_trading": cap.paper_trading,
            "live_permission": cap.live_permission,
            "trade_approval": cap.trade_approval,
            "config_update": cap.config_update,
            "user_management": cap.user_management,
            "audit_log_access": cap.audit_log_access,
            "diagnostics_access": cap.diagnostics_access,
            "kill_switch": cap.kill_switch,
            "risk_settings": cap.risk_settings,
            "permissions": ", ".join(sorted(allowed)),
            "description": cap.description,
        })
    return rows


def role_allows_trading(role: str | DashboardRole | None) -> bool:
    return bool({"runtime.paper_start", "runtime.paper_stop", "trade_approval.view"} & permissions_for_role(role))


def role_allows_diagnostics(role: str | DashboardRole | None) -> bool:
    return has_permission(role, "system.diagnostics.view")


def role_allows_audit_access(role: str | DashboardRole | None) -> bool:
    return has_permission(role, "dashboard.view_audit_logs")


def role_allows_page(
    role: str | DashboardRole | None,
    *,
    required_roles: tuple[str, ...] = (),
    admin_only: bool = False,
    audit_access_required: bool = False,
    trading_permission_required: bool = False,
    diagnostics_permission_required: bool = False,
) -> bool:
    normalized = normalize_role(role)
    if admin_only and not has_permission(normalized, "admin.settings.view"):
        return False
    if required_roles and normalized.value not in {str(r).upper().replace(" ", "_") for r in required_roles}:
        return False
    if audit_access_required and not has_permission(normalized, "dashboard.view_audit_logs"):
        return False
    if trading_permission_required and not role_allows_trading(normalized):
        return False
    if diagnostics_permission_required and not has_permission(normalized, "system.diagnostics.view"):
        return False
    return True
