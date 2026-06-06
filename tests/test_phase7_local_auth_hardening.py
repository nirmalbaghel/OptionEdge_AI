from __future__ import annotations

import hashlib
import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.auth import (
    DashboardAuthConfig,
    LocalAuthSessionStore,
    LoginAttemptGuard,
    PasswordPolicyConfig,
    RegistrationRequest,
    SessionAuditLogger,
    SessionRuntimeManager,
    UserStore,
    build_auth_cookie_header,
    build_clear_auth_cookie_header,
    dashboard_auth_access_state,
    dashboard_developer_compatibility_context,
    hash_session_token,
    read_cookie_value,
    validate_password_policy,
)
from optionedge_ai.realtime_dashboard.auth.rbac import role_allows_trading
from optionedge_ai.realtime_dashboard.auth.safe_config_writer import mask_secret
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import filter_pages_for_role, render_dashboard_page

EXPECTED_LAUNCH_HASH = "3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120"


def test_phase7_password_policy_accepts_strong_and_rejects_weak_defaults_username() -> None:
    policy = PasswordPolicyConfig(min_length=12, require_upper=True, require_lower=True, require_number=True, require_special=True)
    assert validate_password_policy("Str0ng!Password", username="nirmal", policy=policy).accepted is True

    weak = validate_password_policy("password123", username="user", policy=policy)
    assert weak.accepted is False
    assert any("Default" in reason or "uppercase" in reason or "special" in reason for reason in weak.reasons)

    with_username = validate_password_policy("Nirmal@123456", username="nirmal", policy=policy)
    assert with_username.accepted is False
    assert any("username" in reason.lower() for reason in with_username.reasons)


def test_phase7_user_store_uses_policy_without_default_credentials(tmp_path: Path) -> None:
    store = UserStore(tmp_path / "users.json")
    policy = PasswordPolicyConfig(min_length=12, require_special=True)
    user = store.register(
        RegistrationRequest(
            display_name="Nirmal Admin",
            username="admin",
            password="NirmalStrong@123",
            confirm_password="NirmalStrong@123",
        ),
        password_policy=policy,
    )
    assert user.role == "ADMIN"
    assert "NirmalStrong@123" not in (tmp_path / "users.json").read_text(encoding="utf-8")


def test_phase7_auth_session_token_is_hashed_and_not_stored_plaintext(tmp_path: Path) -> None:
    store = LocalAuthSessionStore(tmp_path / "auth_sessions.json")
    token, record = store.create_session_token(user_id="u1", username="admin", role="ADMIN", ttl_minutes=30, runtime_session_id="ses_1")
    raw = (tmp_path / "auth_sessions.json").read_text(encoding="utf-8")
    assert token not in raw
    assert record.token_hash == hash_session_token(token)
    assert len(record.token_hash) == 64
    validated = store.validate_session_token(token)
    assert validated is not None
    assert validated.username == "admin"
    assert store.list_active_sessions_by_user("u1")[0]["token_hash"] != record.token_hash


def test_phase7_expired_and_revoked_tokens_are_rejected(tmp_path: Path) -> None:
    store = LocalAuthSessionStore(tmp_path / "auth_sessions.json")
    token, _ = store.create_session_token(user_id="u1", username="viewer", role="VIEWER", ttl_minutes=1)
    assert store.validate_session_token(token) is not None
    assert store.expire_session_token(token) is True
    assert store.validate_session_token(token) is None

    token2, _ = store.create_session_token(user_id="u1", username="viewer", role="VIEWER", ttl_minutes=1)
    assert store.revoke_session_token(token2) is True
    assert store.validate_session_token(token2) is None


def test_phase7_secure_cookie_create_read_and_clear() -> None:
    header = build_auth_cookie_header("oeai_session", "TOKEN_VALUE", max_age_seconds=120, secure=False)
    assert "HttpOnly" in header
    assert "SameSite=Lax" in header
    assert "TOKEN_VALUE" in header
    assert read_cookie_value({"Cookie": header}, "oeai_session") == "TOKEN_VALUE"
    clear = build_clear_auth_cookie_header("oeai_session")
    assert "Max-Age=0" in clear


def test_phase7_login_attempt_lockout_and_no_username_enumeration(tmp_path: Path) -> None:
    audit = SessionAuditLogger(tmp_path / "auth_audit.jsonl")
    guard = LoginAttemptGuard(tmp_path / "attempts.json", audit_logger=audit)
    assert guard.is_locked("missing-user") is False
    guard.record_failed_attempt("missing-user", max_failures=2, lockout_minutes=10, ip_address="127.0.0.1")
    rec = guard.record_failed_attempt("missing-user", max_failures=2, lockout_minutes=10, ip_address="127.0.0.1")
    assert rec.failed_count == 2
    assert guard.is_locked("missing-user") is True
    assert guard.public_failure_message == "Invalid credentials or access is temporarily unavailable."
    events = audit.read_events()
    assert any(e["event_type"] == "AUTH_LOCKOUT_TRIGGERED" for e in events)


def test_phase7_session_persistence_restores_role_context(tmp_path: Path) -> None:
    audit = SessionAuditLogger(tmp_path / "sessions.jsonl")
    runtime = SessionRuntimeManager(audit_logger=audit)
    session = runtime.create_session("u1", "admin", "ADMIN", start_market_scan=False)
    auth_store = LocalAuthSessionStore(tmp_path / "auth_sessions.json")
    token, record = auth_store.create_session_token(user_id="u1", username="admin", role="ADMIN", runtime_session_id=session.session_id)
    cookie = build_auth_cookie_header("oeai_session", token, max_age_seconds=3600)
    restored = auth_store.validate_session_token(read_cookie_value({"Cookie": cookie}, "oeai_session"))
    assert restored is not None
    assert restored.role == "ADMIN"
    assert "userrights" in {page.page_id for page in filter_pages_for_role(restored.role, session_available=True)}


def test_phase7_logout_revokes_token_and_clears_cookie(tmp_path: Path) -> None:
    audit = SessionAuditLogger(tmp_path / "sessions.jsonl")
    runtime = SessionRuntimeManager(audit_logger=audit, graceful_stop_callbacks=[lambda s: "STOPPED"])
    session = runtime.create_session("u1", "admin", "ADMIN", start_market_scan=False)
    store = LocalAuthSessionStore(tmp_path / "auth_sessions.json")
    token, _ = store.create_session_token(user_id="u1", username="admin", role="ADMIN", runtime_session_id=session.session_id)
    assert store.revoke_session_token(token) is True
    closed = runtime.logout(session.session_id, logout_type="MANUAL")
    assert closed is not None
    assert closed.background_process_cleanup_status == "GRACEFUL_STOPPED"
    assert store.validate_session_token(token) is None
    assert "Max-Age=0" in build_clear_auth_cookie_header("oeai_session")


def test_phase7_dashboard_auth_access_state_preserves_developer_flow_when_disabled() -> None:
    disabled = DashboardAuthConfig(enabled=False, require_auth_for_dashboard=True)
    assert dashboard_developer_compatibility_context(disabled)["developer_flow_preserved"] is True
    assert dashboard_auth_access_state(disabled, has_valid_session=False)["dashboard_allowed"] is True

    optional = DashboardAuthConfig(enabled=True, require_auth_for_dashboard=False)
    assert dashboard_auth_access_state(optional, has_valid_session=False)["status"] == "ALLOW_DEVELOPER_FLOW"

    protected = DashboardAuthConfig(enabled=True, require_auth_for_dashboard=True)
    assert dashboard_auth_access_state(protected, has_valid_session=False)["status"] == "LOGIN_REQUIRED"
    assert dashboard_auth_access_state(protected, has_valid_session=True)["status"] == "ALLOW_AUTHENTICATED"


def test_phase7_audit_logs_mask_session_token_and_secrets(tmp_path: Path) -> None:
    audit = SessionAuditLogger(tmp_path / "sessions.jsonl")
    runtime = SessionRuntimeManager(audit_logger=audit)
    session = runtime.create_session("u1", "admin", "ADMIN", start_market_scan=False)
    secret_token = "SESSION_TOKEN_SHOULD_NOT_APPEAR_123456789"
    audit.write(
        "AUTH_SESSION_CREATED",
        session,
        extra={
            "session_token": secret_token,
            "access_token": "ACCESS_TOKEN_SHOULD_NOT_APPEAR_123456789",
            "telegram_bot_token": "TELEGRAM_TOKEN_SHOULD_NOT_APPEAR_123456789",
            "telegram_chat_id": "211986123456",
            "password": "NeverLogThis@123",
        },
    )
    raw = (tmp_path / "sessions.jsonl").read_text(encoding="utf-8")
    assert secret_token not in raw
    assert "ACCESS_TOKEN_SHOULD_NOT_APPEAR" not in raw
    assert "TELEGRAM_TOKEN_SHOULD_NOT_APPEAR" not in raw
    assert "NeverLogThis" not in raw
    assert "211986123456" not in raw
    assert mask_secret(secret_token) in raw


def test_phase7_phase6_nav_phase5_login_phase4_decision_still_work() -> None:
    assert role_allows_trading("DEVELOPER_SUPPORT") is False
    assert "decisiontruth" in {page.page_id for page in filter_pages_for_role("DEVELOPER_SUPPORT", session_available=True)}
    assert "userrights" in {page.page_id for page in filter_pages_for_role("VIEWER", session_available=False)}
    decision = render_dashboard_page("decisiontruth")
    assert 'id="page-decisiontruth"' in decision
    assert "Decision Truth Journey" in decision
    assert 'id="page-userrights"' in DASHBOARD_HTML


def test_phase7_no_broker_kite_order_flow_in_auth_hardening_modules() -> None:
    paths = [
        Path("optionedge_ai/realtime_dashboard/auth/local_auth_session_store.py"),
        Path("optionedge_ai/realtime_dashboard/auth/cookie_helper.py"),
        Path("optionedge_ai/realtime_dashboard/auth/password_policy.py"),
        Path("optionedge_ai/realtime_dashboard/auth/login_attempt_guard.py"),
        Path("optionedge_ai/realtime_dashboard/auth/auth_config.py"),
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    forbidden = ("KiteConnect", "KiteTicker", "place_order", "regular_order", "DecisionPipeline", "LiveSnapshotProvider")
    for token in forbidden:
        assert token not in text


def test_phase7_launch_json_preserved_exactly() -> None:
    digest = hashlib.sha256(Path(".vscode/launch.json").read_bytes()).hexdigest()
    assert digest == EXPECTED_LAUNCH_HASH
