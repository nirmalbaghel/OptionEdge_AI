"""Dashboard authentication configuration helpers.

The defaults preserve the existing developer dashboard flow: authentication is
available but not forced unless explicitly enabled and dashboard protection is
requested in YAML.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class PasswordPolicyConfig:
    min_length: int = 10
    require_upper: bool = True
    require_lower: bool = True
    require_number: bool = True
    require_special: bool = False


@dataclass(frozen=True)
class DashboardAuthConfig:
    enabled: bool = False
    session_cookie_name: str = "oeai_session"
    session_ttl_minutes: int = 480
    require_auth_for_dashboard: bool = False
    cookie_secure: bool = False
    login_lockout_max_failures: int = 5
    login_lockout_minutes: int = 15
    password_policy: PasswordPolicyConfig = field(default_factory=PasswordPolicyConfig)
    auth_session_store_path: str = "data/auth/auth_sessions.json"
    login_attempt_store_path: str = "data/auth/login_attempts.json"


def _bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


def _int(value: Any, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def dashboard_auth_config_from_settings(settings: Any) -> DashboardAuthConfig:
    """Build auth config from Settings-like object without requiring YAML edits."""

    policy_raw = settings.get("dashboard_auth.password_policy", {}) or {}
    policy = PasswordPolicyConfig(
        min_length=_int(policy_raw.get("min_length"), PasswordPolicyConfig.min_length),
        require_upper=_bool(policy_raw.get("require_upper"), PasswordPolicyConfig.require_upper),
        require_lower=_bool(policy_raw.get("require_lower"), PasswordPolicyConfig.require_lower),
        require_number=_bool(policy_raw.get("require_number"), PasswordPolicyConfig.require_number),
        require_special=_bool(policy_raw.get("require_special"), PasswordPolicyConfig.require_special),
    )
    return DashboardAuthConfig(
        enabled=_bool(settings.get("dashboard_auth.enabled", False), False),
        session_cookie_name=str(settings.get("dashboard_auth.session_cookie_name", "oeai_session") or "oeai_session"),
        session_ttl_minutes=max(1, _int(settings.get("dashboard_auth.session_ttl_minutes", 480), 480)),
        require_auth_for_dashboard=_bool(settings.get("dashboard_auth.require_auth_for_dashboard", False), False),
        cookie_secure=_bool(settings.get("dashboard_auth.cookie_secure", False), False),
        login_lockout_max_failures=max(1, _int(settings.get("dashboard_auth.login_lockout_max_failures", 5), 5)),
        login_lockout_minutes=max(1, _int(settings.get("dashboard_auth.login_lockout_minutes", 15), 15)),
        password_policy=policy,
        auth_session_store_path=str(settings.get("dashboard_auth.auth_session_store_path", "data/auth/auth_sessions.json")),
        login_attempt_store_path=str(settings.get("dashboard_auth.login_attempt_store_path", "data/auth/login_attempts.json")),
    )


def dashboard_developer_compatibility_context(config: DashboardAuthConfig) -> dict[str, object]:
    """Return old-flow compatibility state for dashboard auth settings."""

    return {
        "auth_enabled": config.enabled,
        "require_auth_for_dashboard": config.require_auth_for_dashboard,
        "role_context_available": False,
        "developer_flow_preserved": (not config.enabled) or (not config.require_auth_for_dashboard),
    }


def dashboard_auth_access_state(config: DashboardAuthConfig, has_valid_session: bool) -> dict[str, object]:
    """Describe whether dashboard route should render or ask for login.

    This pure helper is used by tests and server wiring so optional auth never
    accidentally breaks old developer profiles.
    """

    if not config.enabled or not config.require_auth_for_dashboard:
        return {"status": "ALLOW_DEVELOPER_FLOW", "dashboard_allowed": True, "developer_flow_preserved": True}
    if has_valid_session:
        return {"status": "ALLOW_AUTHENTICATED", "dashboard_allowed": True, "developer_flow_preserved": False}
    return {"status": "LOGIN_REQUIRED", "dashboard_allowed": False, "developer_flow_preserved": False}
