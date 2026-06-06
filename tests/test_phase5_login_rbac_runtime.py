from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from optionedge_ai.realtime_dashboard.auth import (
    RegistrationRequest,
    SafeYamlConfigUpdater,
    SessionAuditLogger,
    SessionRuntimeManager,
    UserStore,
    mask_secret,
    render_login_page,
    render_user_rights_page,
)
from optionedge_ai.realtime_dashboard.auth.rbac import can_access_admin_page, is_action_allowed
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page

def test_login_page_renders_minimal_required_fields_and_branding() -> None:
    html = render_login_page(first_admin_bootstrap=True)
    assert "OptionEdge_AI" in html
    assert "Institutional Decision Transparency" in html
    assert "username" in html
    assert "password" in html
    assert "Zerodha" in html
    assert "access_code" in html
    assert "telegram_bot_token" in html
    assert "telegram_chat_id" in html
    assert "First admin bootstrap is active" in html
    assert "No raw main.py launch from browser login" not in html


def test_registration_store_first_admin_bootstrap_and_no_default_users(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    assert store.list_users() == []
    assert store.needs_first_admin_bootstrap() is True
    user = store.register(
        RegistrationRequest(
            display_name="Nirmal Admin",
            username="admin",
            password="StrongPass123",
            confirm_password="StrongPass123",
            broker="Zerodha",
        )
    )
    assert user.role == "ADMIN"
    assert user.status == "ACTIVE"
    assert store.needs_first_admin_bootstrap() is False
    assert store.authenticate("admin", "StrongPass123") is not None


def test_rbac_role_model_and_admin_page_guard() -> None:
    assert can_access_admin_page("ADMIN") is True
    assert can_access_admin_page("TRADER") is False
    assert is_action_allowed("ADMIN", "users:manage") is True
    assert is_action_allowed("TRADER", "paper:trade") is True
    assert is_action_allowed("TRADER", "users:manage") is False
    assert is_action_allowed("VIEWER", "trade:approve") is False
    blocked = render_user_rights_page([], current_role="TRADER")
    assert "Access blocked" in blocked
    admin = render_user_rights_page([], current_role="ADMIN")
    assert "User Directory" in admin
    assert "Role Permissions Matrix" in admin
    assert "ADMIN ONLY" in admin


def test_safe_yaml_config_update_masks_and_atomic_replaces(tmp_path: Path) -> None:
    config = tmp_path / "app_config.yaml"
    config.write_text(
        yaml.safe_dump({"broker": {"name": "zerodha", "access_token": "old"}, "notifications": {"telegram": {}}}),
        encoding="utf-8",
    )
    audit = tmp_path / "audit.jsonl"
    updater = SafeYamlConfigUpdater(config)
    updates = updater.build_onboarding_updates(
        broker="Zerodha",
        access_code="ACCESS_TOKEN_1234567890",
        telegram_bot_token="BOT_TOKEN_1234567890",
        telegram_chat_id="211986123456",
    )
    result = updater.apply_updates(updates, actor="admin", audit_log_path=audit)
    assert result.status == "UPDATED"
    assert Path(result.backup_path).exists()
    assert result.masked_updates["broker.access_token"] == "ACCE...7890"
    assert result.masked_updates["notifications.telegram.bot_token"] == "BOT_...7890"
    assert "ACCESS_TOKEN_1234567890" not in json.dumps(result.to_audit_dict())
    loaded = yaml.safe_load(config.read_text(encoding="utf-8"))
    assert loaded["broker"]["access_token"] == "ACCESS_TOKEN_1234567890"
    assert loaded["notifications"]["telegram"]["chat_id"] == "211986123456"
    assert audit.exists()
    assert "ACCESS_TOKEN_1234567890" not in audit.read_text(encoding="utf-8")


def test_session_audit_logout_heartbeat_and_browser_close(tmp_path: Path) -> None:
    audit = SessionAuditLogger(tmp_path / "sessions.jsonl")
    calls: list[str] = []
    mgr = SessionRuntimeManager(
        audit,
        runtime_start_callback=lambda s: calls.append("start") or "STARTED",
        graceful_stop_callbacks=[lambda s: calls.append("graceful") or "STOPPED"],
        force_stop_callback=lambda s: calls.append("force") or "FORCED",
    )
    session = mgr.create_session(
        user_id="u1",
        username="admin",
        role="ADMIN",
        ip_address="127.0.0.1",
        browser_user_agent="pytest",
        config_updated=True,
        start_market_scan=True,
    )
    assert session.market_scan_started is True
    mgr.heartbeat(session.session_id)
    closed = mgr.logout(session.session_id, logout_type="MANUAL")
    assert closed is not None
    assert closed.background_process_cleanup_status == "GRACEFUL_STOPPED"
    assert calls == ["start", "graceful"]
    events = audit.read_events()
    assert any(e["event_type"] == "LOGIN" for e in events)
    assert any(e["event_type"] == "LOGOUT" for e in events)

    mgr2 = SessionRuntimeManager(audit, graceful_stop_callbacks=[lambda s: "STOPPED"])
    s2 = mgr2.create_session("u2", "trader", "TRADER", start_market_scan=False)
    s2.last_heartbeat = "2000-01-01T00:00:00+00:00"
    expired = mgr2.expire_inactive_sessions(heartbeat_timeout_seconds=1)
    assert expired and expired[0].logout_type == "BROWSER_CLOSE"
    assert any(e["event_type"] == "AUTO_LOGOUT_BROWSER_CLOSED" for e in audit.read_events())


def test_phase5_user_rights_page_registered_and_dashboard_preserved() -> None:
    page = get_page_definition("userrights")
    assert page is not None
    assert page.required_roles == ("ADMIN",)
    assert page.nav_group == "Admin & Settings"
    html = render_dashboard_page("userrights")
    assert 'id="page-userrights"' in html
    assert "Role Permissions Matrix" in html
    assert 'data-page="userrights"' in DASHBOARD_HTML
    assert 'id="page-decisiontruth"' in DASHBOARD_HTML
    for old_page in ("page-command", "page-optionchainpro", "page-datebacktest", "page-backtestpro"):
        assert f'id="{old_page}"' in DASHBOARD_HTML


def test_no_broker_kite_order_flow_in_login_rbac_modules() -> None:
    paths = [
        Path("optionedge_ai/realtime_dashboard/auth/login_page.py"),
        Path("optionedge_ai/realtime_dashboard/auth/user_rights_page.py"),
        Path("optionedge_ai/realtime_dashboard/auth/session_runtime_manager.py"),
        Path("optionedge_ai/realtime_dashboard/auth/rbac.py"),
    ]
    text = "\n".join(p.read_text(encoding="utf-8") for p in paths)
    forbidden = ("KiteConnect", "KiteTicker", "place_order", "regular_order", "DecisionPipeline", "LiveSnapshotProvider")
    for token in forbidden:
        assert token not in text


def test_launch_json_preserves_existing_profiles_and_uses_single_config_runtime_profiles() -> None:
    launch = json.loads(Path(".vscode/launch.json").read_text(encoding="utf-8"))
    names = {c.get("name") for c in launch.get("configurations", [])}
    assert "OptionEdge_AI - Continuous Paper + Browser Dashboard" in names
    assert "OptionEdge_AI - Refresh Zerodha Instruments" in names
    assert "OptionEdge_AI - Browser Dashboard Server" in names
    assert "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan" in names
    text = Path(".vscode/launch.json").read_text(encoding="utf-8")
    assert "app_config_admin_dashboard.yaml" not in text
    assert "OptionEdge_AI - Dashboard Login Server" not in text
