from __future__ import annotations

import copy
import http.client
import json
import threading
from pathlib import Path

from optionedge_ai.config.settings import Settings
from optionedge_ai.realtime_dashboard.auth.rbac import (
    DashboardRole,
    has_permission,
    permission_summary,
    permissions_for_role,
)
from optionedge_ai.realtime_dashboard.auth.session_identity import build_dashboard_session_identity, initials_for
from optionedge_ai.realtime_dashboard.auth.runtime_binding import RuntimeBindingRecord, RuntimeBindingStore
from optionedge_ai.realtime_dashboard.auth.session_runtime_manager import RuntimeSession, SessionAuditLogger
from optionedge_ai.realtime_dashboard.auth.user_store import RegistrationRequest, UserStore
from optionedge_ai.realtime_dashboard.runtime_profile import build_dashboard_runtime_profile
from optionedge_ai.realtime_dashboard.server import RealtimeDashboardServer

ROOT = Path(__file__).resolve().parents[1]


def _settings(tmp_path: Path) -> Settings:
    base = Settings.load(ROOT / "config" / "app_config.yaml")
    data = copy.deepcopy(base.data)
    data.setdefault("dashboard_auth", {})
    data["dashboard_auth"]["user_store_path"] = str(tmp_path / "users.json")
    data["dashboard_auth"]["auth_session_store_path"] = str(tmp_path / "sessions.json")
    data["dashboard_auth"]["login_attempt_store_path"] = str(tmp_path / "attempts.json")
    data["dashboard_auth"]["session_audit_path"] = str(tmp_path / "dashboard_sessions.jsonl")
    data["dashboard_auth"]["config_audit_path"] = str(tmp_path / "config_audit.jsonl")
    data["dashboard_auth"]["require_auth_for_dashboard"] = True
    data.setdefault("runtime_binding", {})
    data["runtime_binding"]["binding_store_path"] = str(tmp_path / "runtime_bindings.json")
    data["runtime_binding"]["enabled"] = True
    data["runtime_binding"]["start_after_login"] = False
    data.setdefault("credential_vault", {})
    data["credential_vault"]["path"] = str(tmp_path / "vault.json")
    data["credential_vault"]["audit_log_path"] = str(tmp_path / "vault_audit.jsonl")
    data.setdefault("config_governance", {})
    data["config_governance"]["change_request_store_path"] = str(tmp_path / "config_changes.json")
    data.setdefault("broker", {})
    data["broker"]["access_token"] = "test_access_token_abcdef"
    return Settings(data, str(ROOT / "config" / "app_config.yaml"))


def _serve_request(server: RealtimeDashboardServer, method: str, path: str, body: dict | None = None, cookie: str = ""):
    httpd = server._make_server()
    host, port = httpd.server_address
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection(host, port, timeout=5)
        headers = {}
        payload = None
        if body is not None:
            payload = json.dumps(body)
            headers["Content-Type"] = "application/json"
        if cookie:
            headers["Cookie"] = cookie
        conn.request(method, path, body=payload, headers=headers)
        resp = conn.getresponse()
        text = resp.read().decode("utf-8", errors="replace")
        set_cookie = resp.getheader("Set-Cookie") or ""
        ctype = resp.getheader("Content-Type") or ""
        conn.close()
        return resp.status, ctype, text, set_cookie
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)


def _create_user(settings: Settings, *, username: str, role: str, first: bool = False):
    store = UserStore(settings.get("dashboard_auth.user_store_path"))
    req = RegistrationRequest(
        display_name=username.title(),
        username=username,
        password="StrongPass123!",
        confirm_password="StrongPass123!",
        requested_role=role,
    )
    user = store.register(req, first_admin_bootstrap=first)
    user.status = "ACTIVE"
    users = store._load()
    for idx, existing in enumerate(users):
        if existing.username == user.username:
            users[idx] = user
    store._save(users)
    return user


def _login(settings: Settings, username: str):
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="login", runtime_mode="PAPER")
    status, ctype, body, cookie = _serve_request(server, "POST", "/api/auth/login", {"username": username, "password": "StrongPass123!", "access_code": "tok_123456789"})
    assert status == 200, body
    assert "dashboard_auth" in cookie or "oe_dashboard" in cookie or cookie
    return cookie.split(";", 1)[0]


def test_session_audit_write_failure_does_not_raise(monkeypatch, tmp_path):
    logger = SessionAuditLogger(tmp_path / "dashboard_sessions.jsonl")
    session = RuntimeSession(
        session_id="ses_test",
        user_id="u1",
        username="admin",
        role="ADMIN",
        login_time="2026-06-04T00:00:00+00:00",
    )

    def fail_open(*args, **kwargs):
        raise PermissionError("locked audit file")

    monkeypatch.setattr(Path, "open", fail_open)
    logger.write("LOGIN", session)
    assert "PermissionError" in logger.last_write_error


def test_runtime_binding_store_write_failure_does_not_raise(monkeypatch, tmp_path):
    store = RuntimeBindingStore(tmp_path / "runtime_bindings.json")
    record = RuntimeBindingRecord(
        auth_session_id="auth_1",
        runtime_session_id="rt_1",
        username="admin",
        role="ADMIN",
        runtime_status="RUNNING",
        started_at="2026-06-04T00:00:00+00:00",
    )

    def fail_write_text(*args, **kwargs):
        raise PermissionError("locked runtime binding store")

    monkeypatch.setattr(Path, "write_text", fail_write_text)
    bound = store.bind(record)
    assert bound.auth_session_id == "auth_1"
    assert "PermissionError" in store.last_io_error
    assert any(str(note).startswith("binding_store_persist_degraded=") for note in bound.notes)


def test_rbac_permission_matrix_denies_live_and_full_secret_for_all_roles():
    for role in [DashboardRole.ADMIN, DashboardRole.TRADER, DashboardRole.VIEWER, DashboardRole.AUDITOR, DashboardRole.DEVELOPER_SUPPORT]:
        assert "runtime.live_start" not in permissions_for_role(role)
        assert "runtime.live_stop" not in permissions_for_role(role)
        assert "trade_approval.approve_live" not in permissions_for_role(role)
        assert "secrets.view_full" not in permissions_for_role(role)
    assert has_permission("ADMIN", "admin.users.view")
    assert has_permission("TRADER", "runtime.paper_start")
    assert not has_permission("TRADER", "admin.config.edit")
    assert not has_permission("VIEWER", "runtime.paper_start")
    assert has_permission("AUDITOR", "dashboard.view_audit_logs")
    assert not has_permission("AUDITOR", "trade_approval.approve_paper")


def test_session_identity_models_admin_direct_and_roles():
    profile = build_dashboard_runtime_profile(Settings.load(ROOT / "config" / "app_config.yaml"), dashboard_auth_mode="admin-direct", runtime_mode="PAPER", auto_start_scan=True)
    identity = build_dashboard_session_identity(record=object(), runtime_profile=profile, admin_direct=True)
    assert identity.username == "Admin"
    assert identity.role == "Administrator"
    assert identity.user_type == "DEVELOPER_ADMIN"
    assert identity.auth_mode == "ADMIN_DIRECT"
    assert identity.initials == "AD"
    assert identity.permission_summary["admin_access"] is True
    assert any(a["label"] == "User Management" for a in identity.avatar_actions)
    assert initials_for("Nirmal Kumar") == "NK"


def test_admin_direct_session_endpoint_avatar_payload_is_role_aware(tmp_path):
    settings = _settings(tmp_path)
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="admin-direct", runtime_mode="PAPER", auto_start_scan=True)
    status, ctype, body, _ = _serve_request(server, "GET", "/api/auth/session")
    assert status == 200
    payload = json.loads(body)
    assert payload["username"] == "Admin"
    assert payload["role"] == "Administrator"
    assert payload["auth_mode"] == "ADMIN_DIRECT"
    assert payload["user_type"] == "DEVELOPER_ADMIN"
    assert payload["token_source"] == "CONFIG TOKEN"
    assert payload["permission_summary"]["config_governance"] is True
    labels = {a["label"] for a in payload["avatar_actions"]}
    assert {"Runtime Control", "User Management", "Config Governance", "Open Login Page", "Logout / End Session"} <= labels


def test_trader_login_session_menu_excludes_admin_actions_and_forbids_admin_api(tmp_path):
    settings = _settings(tmp_path)
    _create_user(settings, username="nirmal", role="TRADER", first=True)  # bootstrap as admin first
    # Convert the only user to TRADER for this isolated authorization test.
    store = UserStore(settings.get("dashboard_auth.user_store_path"))
    users = store._load(); users[0].role = "TRADER"; store._save(users)
    cookie = _login(settings, "nirmal")
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="login", runtime_mode="PAPER")
    status, _, body, _ = _serve_request(server, "GET", "/api/auth/session", cookie=cookie)
    assert status == 200
    payload = json.loads(body)
    assert payload["username"] == "nirmal"
    assert payload["role"] == "Trader"
    assert payload["auth_mode"] == "LOGIN"
    labels = {a["label"] for a in payload["avatar_actions"]}
    assert "Runtime Control" in labels
    assert "Trade Approval Queue" in labels
    assert "User Management" not in labels
    assert "Config Governance" not in labels

    status, _, body, _ = _serve_request(server, "GET", "/api/auth/config-governance", cookie=cookie)
    assert status == 403
    forbidden = json.loads(body)
    assert forbidden["status"] == "FORBIDDEN"
    assert forbidden["required_permission"] == "admin.config.view"
    assert forbidden["user_role"] == "TRADER"


def test_viewer_and_auditor_permissions_are_read_only(tmp_path):
    settings = _settings(tmp_path)
    _create_user(settings, username="viewer", role="VIEWER", first=True)
    store = UserStore(settings.get("dashboard_auth.user_store_path"))
    users = store._load(); users[0].role = "VIEWER"; store._save(users)
    cookie = _login(settings, "viewer")
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="login", runtime_mode="PAPER")
    status, _, body, _ = _serve_request(server, "GET", "/api/auth/session", cookie=cookie)
    assert status == 200
    viewer = json.loads(body)
    assert viewer["role"] == "Viewer"
    assert viewer["permission_summary"]["runtime_control"] is False
    assert "runtime.paper_start" not in viewer["permissions"]

    status, _, body, _ = _serve_request(server, "GET", "/api/auth/runtime-control", cookie=cookie)
    assert status == 403
    assert json.loads(body)["required_permission"] == "runtime.view"

    assert has_permission("AUDITOR", "dashboard.view_audit_logs")
    assert has_permission("AUDITOR", "dashboard.view_data_truth")
    assert not has_permission("AUDITOR", "runtime.paper_start")


def test_unauthenticated_api_401_and_logout_does_not_clear_config_token(tmp_path):
    settings = _settings(tmp_path)
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="login", runtime_mode="PAPER")
    status, _, body, _ = _serve_request(server, "GET", "/api/auth/session")
    assert status == 401
    assert json.loads(body)["status"] == "LOGIN_REQUIRED"

    _create_user(settings, username="adminuser", role="ADMIN", first=True)
    cookie = _login(settings, "adminuser")
    status, _, body, set_cookie = _serve_request(server, "POST", "/api/auth/logout", {}, cookie=cookie)
    assert status == 200
    logout = json.loads(body)
    assert logout["status"] == "LOGOUT_OK"
    assert logout["config_token_cleared"] is False
    assert logout["users_deleted"] is False
    assert "Max-Age=0" in set_cookie


def test_dashboard_html_contains_avatar_rbac_hooks():
    html = (ROOT / "optionedge_ai" / "realtime_dashboard" / "html_page.py").read_text(encoding="utf-8")
    assert "oeUserRuntimeGrid" in html
    assert "oePermissionSummary" in html
    assert "oeUserMenuActions" in html
    assert "function oeLoadSessionIdentity" in html
    assert "function oeApplyRbacToNav" in html
    assert "function oeLogout" in html
