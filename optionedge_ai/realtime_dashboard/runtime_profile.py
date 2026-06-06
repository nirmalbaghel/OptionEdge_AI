from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any


_ALLOWED_AUTH_MODES = {"login", "admin-direct", "disabled"}
_ALLOWED_RUNTIME_MODES = {"PAPER", "LIVE"}


def _bool(value: Any, default: bool = False) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "yes", "on"}


@dataclass(frozen=True)
class DashboardRuntimeProfile:
    auth_mode: str = "login"
    landing_page: str = "tradingwarroom"
    runtime_mode: str = "PAPER"
    auto_start_scan_requested: bool = False
    auto_start_allowed: bool = False
    auto_start_blocked_reason: str = ""
    scan_status: str = "STOPPED"
    kite_token_source: str = "CONFIG TOKEN"
    admin_direct: bool = False
    source: str = "CONFIG_OR_CLI"

    def to_public_dict(self) -> dict[str, Any]:
        return asdict(self)


def normalize_auth_mode(value: Any, default: str = "login") -> str:
    raw = str(value or default or "login").strip().lower().replace("_", "-")
    if raw not in _ALLOWED_AUTH_MODES:
        raise ValueError(f"Invalid dashboard auth mode: {raw}. Allowed values: login, admin-direct, disabled")
    return raw


def normalize_runtime_mode(value: Any, default: str = "PAPER") -> str:
    raw = str(value or default or "PAPER").strip().upper()
    if raw not in _ALLOWED_RUNTIME_MODES:
        raise ValueError(f"Invalid runtime mode: {raw}. Allowed values: PAPER, LIVE")
    return raw


def build_dashboard_runtime_profile(
    settings: Any,
    *,
    dashboard_auth_mode: str | None = None,
    dashboard_landing_page: str | None = None,
    runtime_mode: str | None = None,
    auto_start_scan: bool = False,
) -> DashboardRuntimeProfile:
    config_auth_mode = settings.get("dashboard_auth.default_mode", "login")
    config_landing_page = settings.get("dashboard.default_landing_page", "tradingwarroom")
    config_runtime_mode = settings.get("runtime.default_mode", settings.get("runtime_binding.default_mode", "PAPER"))

    auth_mode = normalize_auth_mode(dashboard_auth_mode or config_auth_mode, "login")
    mode = normalize_runtime_mode(runtime_mode or config_runtime_mode, "PAPER")
    landing_page = str(dashboard_landing_page or config_landing_page or "tradingwarroom").strip().lower() or "tradingwarroom"

    config_admin_auto = _bool(settings.get("runtime.auto_start_scan_for_admin_direct", True), True)
    requested = bool(auto_start_scan) or (auth_mode == "admin-direct" and config_admin_auto)
    live_allowed = _bool(settings.get("runtime.live_auto_start_allowed", False), False)

    allowed = False
    blocked_reason = ""
    scan_status = "STOPPED"
    if requested:
        if mode == "LIVE" and not live_allowed:
            blocked_reason = "AUTO_START_BLOCKED_FOR_LIVE"
            scan_status = "BLOCKED"
        elif auth_mode == "admin-direct" and mode == "PAPER":
            allowed = True
            # The current dashboard server has a safe binding/control plane but does not launch raw main.py.
            # Keep status honest; do not claim real market scan RUNNING from this path.
            scan_status = "AUTO PAPER REQUESTED"
        elif auth_mode == "login":
            blocked_reason = "AUTO_START_DISABLED_FOR_LOGIN_MODE"
            scan_status = "STOPPED"
        else:
            blocked_reason = "AUTO_START_NOT_ALLOWED_FOR_AUTH_MODE"
            scan_status = "STOPPED"

    token_present = bool(str(settings.get("broker.access_token", "") or "").strip())
    kite_token_source = "CONFIG TOKEN" if token_present else "TOKEN_MISSING"

    return DashboardRuntimeProfile(
        auth_mode=auth_mode,
        landing_page=landing_page,
        runtime_mode=mode,
        auto_start_scan_requested=requested,
        auto_start_allowed=allowed,
        auto_start_blocked_reason=blocked_reason,
        scan_status=scan_status,
        kite_token_source=kite_token_source,
        admin_direct=auth_mode == "admin-direct",
        source="VS_CODE_PROFILE_OR_CLI" if dashboard_auth_mode or dashboard_landing_page or runtime_mode or auto_start_scan else "CONFIG",
    )
