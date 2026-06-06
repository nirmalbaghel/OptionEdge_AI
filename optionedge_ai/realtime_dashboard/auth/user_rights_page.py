"""Admin-only user rights page renderer foundation."""
from __future__ import annotations

import json
from html import escape
from typing import Any

from .audit_viewer import config_audit_rows, session_audit_rows
from .credential_audit_viewer import credential_audit_rows
from .rbac import ROLE_CAPABILITIES, can_access_admin_page, role_capability_rows


def _badge(value: object) -> str:
    return "<span class='badge pass'>ALLOW</span>" if bool(value) else "<span class='badge fail'>DENY</span>"


def _status_badge(value: object) -> str:
    text = str(value or "UNKNOWN")
    css = "pass" if text.upper() in {"ACTIVE", "OPEN", "ALLOW", "YES", "OK", "GRACEFUL_STOPPED"} else "info"
    if text.upper() in {"DISABLED", "BLOCKED", "DENY", "FAILED", "FORCE_STOP_ATTEMPTED"}:
        css = "fail"
    return f"<span class='badge {css}'>{escape(text)}</span>"


def _json_cell(value: Any) -> str:
    if value in (None, ""):
        return "—"
    if isinstance(value, (dict, list)):
        return escape(json.dumps(value, ensure_ascii=False, sort_keys=True))
    return escape(str(value))


def _session_rows(rows: list[dict[str, Any]]) -> str:
    return "".join(
        "<tr>"
        f"<td>{escape(str(row.get('session_id', '')))}</td>"
        f"<td>{escape(str(row.get('username', '')))}</td>"
        f"<td>{escape(str(row.get('role', '')))}</td>"
        f"<td>{escape(str(row.get('login_time', '')))}</td>"
        f"<td>{escape(str(row.get('logout_time', '')))}</td>"
        f"<td>{escape(str(row.get('logout_type', '')))}</td>"
        f"<td>{escape(str(row.get('ip_address', '')))}</td>"
        f"<td>{escape(str(row.get('broker_selected', '')))}</td>"
        f"<td>{escape(str(row.get('mode_selected', '')))}</td>"
        f"<td>{_status_badge(row.get('market_scan_started', ''))}</td>"
        f"<td>{_status_badge(row.get('market_scan_stopped', ''))}</td>"
        f"<td>{escape(str(row.get('cleanup_status', '')))}</td>"
        "</tr>"
        for row in rows
    ) or "<tr><td colspan='12'>No session audit rows found yet. Login/logout activity will appear here after Phase 5 runtime sessions are used.</td></tr>"


def _config_rows(rows: list[dict[str, Any]]) -> str:
    return "".join(
        "<tr>"
        f"<td>{escape(str(row.get('event_time', '')))}</td>"
        f"<td>{escape(str(row.get('actor', '')))}</td>"
        f"<td>{escape(str(row.get('config_path', '')))}</td>"
        f"<td>{_json_cell(row.get('masked_updates', {}))}</td>"
        f"<td>{escape(str(row.get('backup_path', '')))}</td>"
        f"<td>{_status_badge(row.get('status', ''))}</td>"
        "</tr>"
        for row in rows
    ) or "<tr><td colspan='6'>No masked config update audit rows found yet.</td></tr>"



def _credential_rows(rows: list[dict[str, Any]]) -> str:
    return "".join(
        "<tr>"
        f"<td>{escape(str(row.get('event_time', '')))}</td>"
        f"<td>{escape(str(row.get('actor', '')))}</td>"
        f"<td>{escape(str(row.get('credential_type', '')))}</td>"
        f"<td>{escape(str(row.get('action', '')))}</td>"
        f"<td>{escape(str(row.get('masked_value', '')))}</td>"
        f"<td>{escape(str(row.get('fingerprint', '')))}</td>"
        f"<td>{_status_badge(row.get('status', ''))}</td>"
        f"<td>{escape(str(row.get('config_reference_updated', '')))}</td>"
        "</tr>"
        for row in rows
    ) or "<tr><td colspan='8'>No credential vault audit rows found yet. Broker/Telegram credential events will appear here after vault mode is used.</td></tr>"

def render_user_rights_page(
    users: list[dict] | None = None,
    current_role: str = "VIEWER",
    session_audit_path: str | None = None,
    config_audit_path: str | None = None,
    credential_audit_path: str | None = None,
) -> str:
    """Render secure admin UX for user rights and audit viewers."""

    if not can_access_admin_page(current_role):
        return """<section id=\"page-userrights\" class=\"page\" data-admin-only=\"true\"><div class=\"title\"><div><h1>User Management & Role Governance</h1><p>Admin-only page. Current role is not authorized.</p></div></div><div class=\"card\"><h3>Access blocked</h3><p class=\"note\">Only ADMIN users can view or change user rights. This foundation does not expose permissions to non-admin roles.</p></div></section>"""
    users = users or []
    rows = "".join(
        f"<tr><td>{escape(str(u.get('username','')))}</td><td>{escape(str(u.get('display_name','')))}</td><td><span class='badge info'>{escape(str(u.get('role','')))}</span></td><td>{_status_badge(u.get('status',''))}</td><td>{escape(str(u.get('last_login','') or 'Never'))}</td><td>{escape(str(u.get('active_session_status','No active session')))}</td><td>{escape(str(u.get('permission_summary','Role based permissions')))}</td><td>approve · disable · change role</td></tr>"
        for u in users
    ) or "<tr><td colspan='8'>No users found. First-admin bootstrap will appear on login when no ADMIN exists.</td></tr>"
    cap_rows = "".join(
        f"<tr><td>{row['role']}</td><td>{_badge(row['dashboard_access'])}</td><td>{_badge(row['paper_trading'])}</td><td>{_badge(row['live_permission'])}</td><td>{_badge(row['trade_approval'])}</td><td>{_badge(row['config_update'])}</td><td>{_badge(row['user_management'])}</td><td>{_badge(row['audit_log_access'])}</td><td>{_badge(row['diagnostics_access'])}</td><td>{_badge(row['kill_switch'])}</td><td>{_badge(row['risk_settings'])}</td><td>{escape(str(row['description']))}</td></tr>"
        for row in role_capability_rows()
    )
    session_rows = _session_rows(session_audit_rows(session_audit_path, limit=25))
    config_rows = _config_rows(config_audit_rows(config_audit_path, limit=25))
    credential_rows = _credential_rows(credential_audit_rows(credential_audit_path, limit=25))
    return f"""<section id=\"page-userrights\" class=\"page\" data-admin-only=\"true\" data-required-role=\"ADMIN\"><div class=\"title\"><div><h1>OptionEdge_AI User Management & Role Governance</h1><p>Secure admin control center for users, roles, permissions, session audit, config update history and runtime cleanup visibility.</p></div><span class=\"pill good\">ADMIN ONLY</span></div><div class=\"card\"><h3>Admin-Only Security Notice</h3><p class=\"note\">This page is read-only/action-placeholder in Phase 9. It does not call broker/Kite/Telegram, does not place orders, does not expose full secrets, and does not force login/RBAC onto old developer flows.</p></div><div class=\"grid two\"><div class=\"card\"><h3>User Directory</h3><div class=\"tableWrap\"><table><thead><tr><th>Username</th><th>Name</th><th>Role</th><th>Status</th><th>Last Login</th><th>Active Session</th><th>Permission Summary</th><th>Actions</th></tr></thead><tbody>{rows}</tbody></table></div></div><div class=\"card\"><h3>Pending Approval Queue & Admin Contract</h3><p class=\"note\">Role-change actions are intentionally placeholders until a stronger persisted local-auth flow is implemented. Every change must write an audit event.</p><ul><li>Approve pending users</li><li>Disable / enable user placeholder</li><li>Change role placeholder</li><li>Session cleanup status visibility</li><li>Masked secret display rules</li><li>No real broker call from this page; no Telegram API call from this page</li><li>Credential vault status and masked audit only</li></ul></div></div><div class=\"card\" style=\"margin-top:14px\"><h3>Role Matrix / Role Permissions Matrix</h3><div class=\"tableWrap\"><table><thead><tr><th>Role</th><th>Dashboard</th><th>Paper</th><th>Live</th><th>Approve</th><th>Config</th><th>Users</th><th>Audit</th><th>Diagnostics</th><th>Kill Switch</th><th>Risk Settings</th><th>Description</th></tr></thead><tbody>{cap_rows}</tbody></table></div></div><div class=\"card\" style=\"margin-top:14px\"><h3>Session Audit Viewer</h3><div class=\"tableWrap\"><table><thead><tr><th>Session ID</th><th>Username</th><th>Role</th><th>Login Time</th><th>Logout Time</th><th>Logout Type</th><th>IP Address</th><th>Broker</th><th>Mode</th><th>Scan Started</th><th>Scan Stopped</th><th>Cleanup Status</th></tr></thead><tbody>{session_rows}</tbody></table></div></div><div class=\"card\" style=\"margin-top:14px\"><h3>Config Update Audit Viewer</h3><p class=\"note\">Only masked update values are rendered. Full access tokens, Telegram bot tokens, API secrets and chat IDs must never appear here.</p><div class=\"tableWrap\"><table><thead><tr><th>Event Time</th><th>Actor</th><th>Config Path</th><th>Masked Updates</th><th>Backup Path</th><th>Status</th></tr></thead><tbody>{config_rows}</tbody></table></div></div><div class=\"card\" style=\"margin-top:14px\"><h3>Credential Vault Audit Viewer</h3><p class=\"note\">Credential events show only masked values/fingerprints. Full access tokens, Telegram bot tokens and chat IDs must never appear here.</p><div class=\"tableWrap\"><table><thead><tr><th>Event Time</th><th>Actor</th><th>Credential Type</th><th>Action</th><th>Masked Value</th><th>Fingerprint</th><th>Status</th><th>Config Ref Updated</th></tr></thead><tbody>{credential_rows}</tbody></table></div></div></section>"""
