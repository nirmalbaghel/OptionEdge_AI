from __future__ import annotations

import hashlib
import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.auth import render_login_page
from optionedge_ai.realtime_dashboard.auth.audit_viewer import config_audit_rows, session_audit_rows
from optionedge_ai.realtime_dashboard.auth.user_rights_page import render_user_rights_page
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import (
    filter_pages_for_role,
    get_navigation_groups_for_role,
    get_page_definition,
    render_dashboard_page,
    role_context,
)

EXPECTED_LAUNCH_HASH = "3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120"


def _ids(pages):
    return {p.page_id for p in pages}


def test_phase6_registry_metadata_extends_pages_safely() -> None:
    admin_page = get_page_definition("userrights")
    assert admin_page is not None
    assert admin_page.admin_only is True
    assert admin_page.audit_access_required is True
    assert admin_page.required_roles == ("ADMIN",)
    assert admin_page.visibility_mode == "session_role_only"
    assert admin_page.nav_display_policy == "admin_only_when_session_available"

    decision_page = get_page_definition("decisiontruth")
    assert decision_page is not None
    assert decision_page.admin_only is False
    assert decision_page.supports_selected_symbol is True
    assert decision_page.nav_display_policy == "show_when_allowed"


def test_phase6_role_navigation_filters_admin_trader_viewer_developer() -> None:
    assert "userrights" in _ids(filter_pages_for_role("ADMIN", session_available=True))
    assert "decisiontruth" in _ids(filter_pages_for_role("ADMIN", session_available=True))

    trader_ids = _ids(filter_pages_for_role("TRADER", session_available=True))
    assert "decisiontruth" in trader_ids
    assert "userrights" not in trader_ids

    viewer_ids = _ids(filter_pages_for_role("VIEWER", session_available=True))
    assert "decisiontruth" in viewer_ids
    assert "userrights" not in viewer_ids

    dev_ids = _ids(filter_pages_for_role("DEVELOPER_SUPPORT", session_available=True))
    assert "decisiontruth" in dev_ids
    assert "userrights" not in dev_ids

    groups = get_navigation_groups_for_role("ADMIN", session_available=True)
    assert "Admin & Settings" in groups


def test_phase6_no_session_preserves_old_developer_dashboard_behavior() -> None:
    no_session_ids = _ids(filter_pages_for_role("VIEWER", session_available=False))
    assert "userrights" in no_session_ids
    assert "decisiontruth" in no_session_ids
    context = role_context(None, session_available=False)
    assert context["role_context_available"] is False
    assert context["developer_flow_preserved"] is True
    assert "userrights" in context["visible_pages"]


def test_phase6_user_rights_admin_ux_sections_and_non_admin_block() -> None:
    users = [
        {
            "username": "admin",
            "display_name": "Admin User",
            "role": "ADMIN",
            "status": "ACTIVE",
            "last_login": "2026-05-30T09:00:00+00:00",
            "active_session_status": "ACTIVE",
            "permission_summary": "Full administrative control",
        }
    ]
    html = render_user_rights_page(users, current_role="ADMIN")
    assert "OptionEdge_AI User Management & Role Governance" in html
    assert "Admin-Only Security Notice" in html
    assert "Pending Approval Queue" in html
    assert "Role Matrix" in html
    assert "Session Audit Viewer" in html
    assert "Config Update Audit Viewer" in html
    assert "No real broker call from this page" in html
    assert "ALLOW" in html and "DENY" in html
    assert "admin" in html

    blocked = render_user_rights_page(users, current_role="TRADER")
    assert "Access blocked" in blocked
    assert "Only ADMIN users" in blocked


def test_phase6_session_and_config_audit_viewers_mask_and_handle_missing(tmp_path: Path) -> None:
    assert session_audit_rows(tmp_path / "missing_sessions.jsonl") == []
    assert config_audit_rows(tmp_path / "missing_config.jsonl") == []

    session_path = tmp_path / "sessions.jsonl"
    session_path.write_text(
        json.dumps(
            {
                "event_type": "LOGIN",
                "session_id": "ses_1",
                "username": "admin",
                "role": "ADMIN",
                "login_time": "2026-05-30T09:00:00+00:00",
                "logout_time": "",
                "logout_type": "",
                "ip_address": "127.0.0.1",
                "broker_selected": "Zerodha",
                "mode_selected": "PAPER",
                "config_updated": True,
                "market_scan_started": True,
                "market_scan_stopped": False,
                "background_process_cleanup_status": "RUNTIME_STARTED",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rows = session_audit_rows(session_path)
    assert rows[0]["session_id"] == "ses_1"
    assert rows[0]["cleanup_status"] == "RUNTIME_STARTED"

    config_path = tmp_path / "config_audit.jsonl"
    secret = "ACCESS_TOKEN_SHOULD_NOT_RENDER_FULL_123456"
    config_path.write_text(
        json.dumps(
            {
                "event": "CONFIG_UPDATED",
                "updated_at": "2026-05-30T09:05:00+00:00",
                "actor": "admin",
                "config_path": "config/app_config.yaml",
                "masked_updates": {"broker.access_token": secret, "notifications.telegram.bot_token": secret},
                "backup_path": "config/app_config.yaml.bak",
                "status": "UPDATED",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    cfg = config_audit_rows(config_path)
    serialized = json.dumps(cfg)
    assert "ACCESS_TOKEN_SHOULD_NOT_RENDER_FULL_123456" not in serialized
    assert "ACCE...3456" in serialized

    page = render_user_rights_page([], current_role="ADMIN", session_audit_path=str(session_path), config_audit_path=str(config_path))
    assert "ses_1" in page
    assert "ACCESS_TOKEN_SHOULD_NOT_RENDER_FULL_123456" not in page
    assert "ACCE...3456" in page


def test_phase6_phase5_login_and_phase4_decision_truth_still_render() -> None:
    login = render_login_page(first_admin_bootstrap=True)
    assert "OptionEdge_AI" in login
    assert "Institutional Decision Transparency" in login
    decision = render_dashboard_page("decisiontruth")
    assert 'id="page-decisiontruth"' in decision
    assert "Decision Truth Journey" in decision
    assert "Index-proxy estimate only" in decision
    admin = render_dashboard_page("userrights")
    assert 'id="page-userrights"' in admin
    assert "Session Audit Viewer" in admin


def test_phase6_old_dashboard_pages_and_selected_symbol_flow_still_exist() -> None:
    for old_page in (
        "page-command",
        "page-optionchainpro",
        "page-datebacktest",
        "page-backtestpro",
        "page-datatruthgate",
        "page-decisiontruth",
        "page-userrights",
    ):
        assert f'id="{old_page}"' in DASHBOARD_HTML
    assert "selectedSymbol" in DASHBOARD_HTML or "instrument" in DASHBOARD_HTML


def test_phase6_no_broker_kite_order_flow_in_admin_rbac_modules() -> None:
    paths = [
        Path("optionedge_ai/realtime_dashboard/auth/user_rights_page.py"),
        Path("optionedge_ai/realtime_dashboard/auth/audit_viewer.py"),
        Path("optionedge_ai/realtime_dashboard/auth/rbac.py"),
        Path("optionedge_ai/realtime_dashboard/page_registry.py"),
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    forbidden = ("KiteConnect", "KiteTicker", "place_order", "regular_order", "DecisionPipeline", "LiveSnapshotProvider")
    for token in forbidden:
        assert token not in text


def test_phase6_launch_json_preserved_exactly() -> None:
    digest = hashlib.sha256(Path(".vscode/launch.json").read_bytes()).hexdigest()
    assert digest == EXPECTED_LAUNCH_HASH
