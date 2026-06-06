"""Auth-gated dashboard runtime binding foundation.

This module intentionally does not import or execute OptionEdge_AI's raw
``main.py`` entry point. It provides a policy-gated adapter contract that can be
wired to a real runtime launcher later while keeping browser login safe today.
"""
from __future__ import annotations

import json
import os
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from .rbac import DashboardRole, normalize_role
from .safe_config_writer import mask_secret


class RuntimeStartupPolicy(str, Enum):
    DISABLED = "disabled"
    DASHBOARD_LOGIN_ONLY = "dashboard_login_only"
    MANUAL_START_REQUIRED = "manual_start_required"
    PAPER_ONLY = "paper_only"
    RESTRICTED_LIVE_REQUIRES_ADMIN = "restricted_live_requires_admin"
    DRY_RUN_ONLY = "dry_run_only"
    NO_RAW_MAIN_PY_FROM_BROWSER = "no_raw_main_py_from_browser"


@dataclass(frozen=True)
class RuntimeBindingConfig:
    enabled: bool = False
    start_after_login: bool = False
    allowed_modes: tuple[str, ...] = ("PAPER",)
    default_mode: str = "PAPER"
    selected_symbols: tuple[str, ...] = ("NIFTY", "BANKNIFTY")
    allow_live_start: bool = False
    require_admin_for_live: bool = True
    force_paper_for_trader: bool = True
    stop_on_logout: bool = True
    graceful_stop_timeout_seconds: int = 10
    policy: RuntimeStartupPolicy = RuntimeStartupPolicy.DISABLED
    binding_store_path: str = "data/auth/runtime_bindings.json"


@dataclass
class RuntimeStartupRequest:
    session_id: str
    auth_session_id: str
    user_id: str
    username: str
    role: str
    broker: str
    trading_mode: str
    selected_symbols: list[str]
    config_updated: bool
    requested_at: str
    requested_by_ip: str
    user_agent: str
    runtime_policy: str
    approval_required: bool = False
    start_reason: str = "LOGIN_SUCCESS"

    def safe_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["role"] = normalize_role(self.role).value
        data["trading_mode"] = str(self.trading_mode or "PAPER").upper()
        return data


@dataclass
class RuntimeStartupResult:
    status: str
    allowed: bool
    reason: str
    runtime_session_id: str = ""
    runtime_status: str = "NOT_STARTED"
    developer_flow_preserved: bool = True
    warnings: list[str] = field(default_factory=list)
    audit_event: str = "RUNTIME_START_DENIED"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RuntimeBindingRecord:
    auth_session_id: str
    runtime_session_id: str
    username: str
    role: str
    runtime_status: str
    started_at: str
    stopped_at: str = ""
    stop_reason: str = ""
    cleanup_status: str = ""
    runtime_policy: str = "disabled"
    selected_symbols: list[str] = field(default_factory=list)
    trading_mode: str = "PAPER"
    config_updated: bool = False
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # Defensive masking in case future metadata adds secrets.
        def clean(key: str, value: Any) -> Any:
            low = key.lower()
            if isinstance(value, dict):
                return {k: clean(k, v) for k, v in value.items()}
            if isinstance(value, list):
                return [clean(key, v) for v in value]
            if any(part in low for part in ("token", "secret", "password", "api_key", "chat_id", "access")):
                return mask_secret(value)
            return value
        return {k: clean(k, v) for k, v in data.items()}


class RuntimeBindingStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.last_io_error: str = ""

    def _load(self) -> list[RuntimeBindingRecord]:
        try:
            if not self.path.exists():
                return []
            raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
            self.last_io_error = ""
            return [RuntimeBindingRecord(**row) for row in raw]
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            self.last_io_error = f"{exc.__class__.__name__}: {exc}"
            return []

    def _save(self, rows: list[RuntimeBindingRecord]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(self.path.suffix + ".tmp")
            tmp.write_text(json.dumps([r.to_dict() for r in rows], indent=2, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, self.path)
            self.last_io_error = ""
        except OSError as exc:
            self.last_io_error = f"{exc.__class__.__name__}: {exc}"

    def bind(self, record: RuntimeBindingRecord) -> RuntimeBindingRecord:
        rows = [r for r in self._load() if r.auth_session_id != record.auth_session_id]
        rows.append(record)
        self._save(rows)
        if self.last_io_error and not any(str(note).startswith("binding_store_persist_degraded=") for note in record.notes):
            record.notes.append(f"binding_store_persist_degraded={self.last_io_error}")
        return record

    def get_by_auth_session(self, auth_session_id: str) -> RuntimeBindingRecord | None:
        for row in self._load():
            if row.auth_session_id == auth_session_id:
                return row
        return None

    def list_by_user(self, username: str) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._load() if r.username == username]

    def list_all(self) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._load()]

    def stop_binding(self, auth_session_id: str, stop_reason: str, cleanup_status: str) -> RuntimeBindingRecord | None:
        rows = self._load()
        changed: RuntimeBindingRecord | None = None
        for row in rows:
            if row.auth_session_id == auth_session_id:
                row.runtime_status = "STOPPED"
                row.stopped_at = datetime.now(timezone.utc).isoformat()
                row.stop_reason = stop_reason
                row.cleanup_status = cleanup_status
                changed = row
                break
        if changed:
            self._save(rows)
        return changed

    def unbind(self, auth_session_id: str, stop_reason: str = "UNBOUND") -> RuntimeBindingRecord | None:
        return self.stop_binding(auth_session_id, stop_reason=stop_reason, cleanup_status="UNBOUND_FROM_AUTH_SESSION")


class ControlledRuntimeAdapter:
    """Safe adapter contract for runtime start/stop from authenticated dashboard.

    The current foundation never imports broker/Kite modules, never submits
    orders, and never launches raw entry points. Future phases may inject a
    supervised runtime callback behind this adapter after policy validation.
    """

    def __init__(self, config: RuntimeBindingConfig, binding_store: RuntimeBindingStore | None = None):
        self.config = config
        self.binding_store = binding_store or RuntimeBindingStore(config.binding_store_path)
        self._in_memory: dict[str, RuntimeBindingRecord] = {}

    def validate_start_request(self, request: RuntimeStartupRequest, *, config_valid: bool = True) -> RuntimeStartupResult:
        role = normalize_role(request.role)
        mode = str(request.trading_mode or self.config.default_mode or "PAPER").upper()
        policy = normalize_runtime_policy(request.runtime_policy or self.config.policy)

        if not self.config.enabled:
            return RuntimeStartupResult("DENIED", False, "RUNTIME_BINDING_DISABLED", developer_flow_preserved=True)
        if policy == RuntimeStartupPolicy.DISABLED:
            return RuntimeStartupResult("DENIED", False, "RUNTIME_POLICY_DISABLED", developer_flow_preserved=True)
        if not self.config.start_after_login and policy != RuntimeStartupPolicy.DASHBOARD_LOGIN_ONLY:
            return RuntimeStartupResult("DENIED", False, "RUNTIME_START_AFTER_LOGIN_DISABLED", developer_flow_preserved=True)
        if policy == RuntimeStartupPolicy.MANUAL_START_REQUIRED:
            return RuntimeStartupResult("DENIED", False, "MANUAL_START_REQUIRED", developer_flow_preserved=False)
        if not config_valid:
            return RuntimeStartupResult("DENIED", False, "MISSING_OR_INVALID_RUNTIME_CONFIG", developer_flow_preserved=False)
        if role == DashboardRole.VIEWER:
            return RuntimeStartupResult("DENIED", False, "VIEWER_ROLE_CANNOT_START_RUNTIME", developer_flow_preserved=False)
        if role == DashboardRole.DEVELOPER_SUPPORT:
            return RuntimeStartupResult("DENIED", False, "DEVELOPER_SUPPORT_RUNTIME_START_DENIED_BY_DEFAULT", developer_flow_preserved=False)
        if mode not in {m.upper() for m in self.config.allowed_modes}:
            return RuntimeStartupResult("DENIED", False, f"TRADING_MODE_NOT_ALLOWED:{mode}", developer_flow_preserved=False)
        if mode == "LIVE":
            if self.config.force_paper_for_trader and role == DashboardRole.TRADER:
                return RuntimeStartupResult("DENIED", False, "TRADER_LIVE_START_FORCED_TO_PAPER", developer_flow_preserved=False)
            if not self.config.allow_live_start:
                return RuntimeStartupResult("DENIED", False, "LIVE_RUNTIME_START_DISABLED", developer_flow_preserved=False)
            if self.config.require_admin_for_live and role != DashboardRole.ADMIN:
                return RuntimeStartupResult("DENIED", False, "LIVE_RUNTIME_REQUIRES_ADMIN", developer_flow_preserved=False)
            if policy != RuntimeStartupPolicy.RESTRICTED_LIVE_REQUIRES_ADMIN:
                return RuntimeStartupResult("DENIED", False, "LIVE_RUNTIME_REQUIRES_RESTRICTED_POLICY", developer_flow_preserved=False)
        elif policy == RuntimeStartupPolicy.RESTRICTED_LIVE_REQUIRES_ADMIN and role != DashboardRole.ADMIN:
            return RuntimeStartupResult("DENIED", False, "RESTRICTED_POLICY_REQUIRES_ADMIN", developer_flow_preserved=False)

        status = "DRY_RUN_READY" if policy == RuntimeStartupPolicy.DRY_RUN_ONLY else "START_ALLOWED"
        runtime_status = "DRY_RUN_ONLY" if policy == RuntimeStartupPolicy.DRY_RUN_ONLY else "READY_TO_START"
        return RuntimeStartupResult(status, True, "POLICY_ALLOWED", runtime_status=runtime_status, developer_flow_preserved=False, audit_event="RUNTIME_START_ALLOWED")

    def prepare_runtime_context(self, request: RuntimeStartupRequest) -> dict[str, Any]:
        return {
            "session_id": request.session_id,
            "auth_session_id": request.auth_session_id,
            "username": request.username,
            "role": normalize_role(request.role).value,
            "broker": request.broker,
            "trading_mode": str(request.trading_mode or self.config.default_mode).upper(),
            "selected_symbols": [s for s in request.selected_symbols if s in {"NIFTY", "BANKNIFTY"}],
            "runtime_policy": normalize_runtime_policy(request.runtime_policy).value,
            "no_raw_entrypoint_launch": True,
            "broker_order_call": False,
        }

    def start_runtime(self, request: RuntimeStartupRequest, *, config_valid: bool = True) -> RuntimeStartupResult:
        validation = self.validate_start_request(request, config_valid=config_valid)
        if not validation.allowed:
            return validation
        runtime_id = f"rt_{secrets.token_hex(10)}"
        status = "DRY_RUN_ONLY" if normalize_runtime_policy(request.runtime_policy) == RuntimeStartupPolicy.DRY_RUN_ONLY else "RUNNING"
        record = RuntimeBindingRecord(
            auth_session_id=request.auth_session_id,
            runtime_session_id=runtime_id,
            username=request.username,
            role=normalize_role(request.role).value,
            runtime_status=status,
            started_at=datetime.now(timezone.utc).isoformat(),
            runtime_policy=normalize_runtime_policy(request.runtime_policy).value,
            selected_symbols=[s for s in request.selected_symbols if s in {"NIFTY", "BANKNIFTY"}],
            trading_mode=str(request.trading_mode or self.config.default_mode).upper(),
            config_updated=bool(request.config_updated),
            cleanup_status="ACTIVE",
            notes=["ControlledRuntimeAdapter foundation only; no raw entrypoint launched and no broker order call made."],
        )
        self.bind_to_session(request.auth_session_id, record)
        return RuntimeStartupResult("STARTED", True, "CONTROLLED_RUNTIME_BOUND", runtime_session_id=runtime_id, runtime_status=status, developer_flow_preserved=False, audit_event="RUNTIME_BOUND_TO_AUTH_SESSION")

    def stop_runtime(self, auth_session_id: str, *, graceful: bool = True, force_after_timeout: bool = True, stop_reason: str = "MANUAL_STOP") -> RuntimeStartupResult:
        existing = self.runtime_status(auth_session_id)
        if not existing.get("runtime_bound"):
            return RuntimeStartupResult("NO_RUNTIME", False, "NO_BOUND_RUNTIME", runtime_status="NOT_BOUND", developer_flow_preserved=False, audit_event="RUNTIME_STOP_FAILED")
        cleanup = "GRACEFUL_STOPPED" if graceful else "FORCE_STOP_ATTEMPTED"
        stopped = self.binding_store.stop_binding(auth_session_id, stop_reason=stop_reason, cleanup_status=cleanup)
        if stopped:
            self._in_memory[auth_session_id] = stopped
        return RuntimeStartupResult("STOPPED", True, "RUNTIME_STOPPED", runtime_session_id=existing.get("runtime_session_id", ""), runtime_status="STOPPED", developer_flow_preserved=False, audit_event="RUNTIME_STOPPED")

    def runtime_status(self, auth_session_id: str) -> dict[str, Any]:
        record = self._in_memory.get(auth_session_id) or self.binding_store.get_by_auth_session(auth_session_id)
        if not record:
            return {"runtime_bound": False, "runtime_status": "NOT_BOUND", "developer_flow_preserved": not self.config.enabled}
        return {"runtime_bound": True, **record.to_dict()}

    def bind_to_session(self, auth_session_id: str, record: RuntimeBindingRecord) -> RuntimeBindingRecord:
        bound = self.binding_store.bind(record)
        self._in_memory[auth_session_id] = bound
        return bound

    def unbind_from_session(self, auth_session_id: str) -> RuntimeBindingRecord | None:
        record = self.binding_store.unbind(auth_session_id)
        if record:
            self._in_memory[auth_session_id] = record
        return record


def normalize_runtime_policy(value: str | RuntimeStartupPolicy | None) -> RuntimeStartupPolicy:
    if isinstance(value, RuntimeStartupPolicy):
        return value
    raw = str(value or "disabled").strip().lower().replace("-", "_")
    try:
        return RuntimeStartupPolicy(raw)
    except ValueError:
        return RuntimeStartupPolicy.DISABLED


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


def _tuple(value: Any, default: tuple[str, ...]) -> tuple[str, ...]:
    if value is None:
        return default
    if isinstance(value, str):
        items = [v.strip().upper() for v in value.split(",")]
    elif isinstance(value, (list, tuple, set)):
        items = [str(v).strip().upper() for v in value]
    else:
        return default
    cleaned = tuple(v for v in items if v)
    return cleaned or default


def runtime_binding_config_from_settings(settings: Any) -> RuntimeBindingConfig:
    return RuntimeBindingConfig(
        enabled=_bool(settings.get("runtime_binding.enabled", False), False),
        start_after_login=_bool(settings.get("runtime_binding.start_after_login", False), False),
        allowed_modes=_tuple(settings.get("runtime_binding.allowed_modes", ["PAPER"]), ("PAPER",)),
        default_mode=str(settings.get("runtime_binding.default_mode", "PAPER") or "PAPER").upper(),
        selected_symbols=_tuple(settings.get("runtime_binding.selected_symbols", ["NIFTY", "BANKNIFTY"]), ("NIFTY", "BANKNIFTY")),
        allow_live_start=_bool(settings.get("runtime_binding.allow_live_start", False), False),
        require_admin_for_live=_bool(settings.get("runtime_binding.require_admin_for_live", True), True),
        force_paper_for_trader=_bool(settings.get("runtime_binding.force_paper_for_trader", True), True),
        stop_on_logout=_bool(settings.get("runtime_binding.stop_on_logout", True), True),
        graceful_stop_timeout_seconds=max(1, _int(settings.get("runtime_binding.graceful_stop_timeout_seconds", 10), 10)),
        policy=normalize_runtime_policy(settings.get("runtime_binding.policy", "disabled")),
        binding_store_path=str(settings.get("runtime_binding.binding_store_path", "data/auth/runtime_bindings.json")),
    )


def build_runtime_startup_request(
    *,
    session_id: str,
    auth_session_id: str,
    user_id: str,
    username: str,
    role: str,
    broker: str,
    trading_mode: str,
    selected_symbols: list[str] | tuple[str, ...],
    config_updated: bool,
    requested_by_ip: str = "",
    user_agent: str = "",
    runtime_policy: str | RuntimeStartupPolicy = RuntimeStartupPolicy.DISABLED,
    approval_required: bool = False,
    start_reason: str = "LOGIN_SUCCESS",
) -> RuntimeStartupRequest:
    return RuntimeStartupRequest(
        session_id=session_id,
        auth_session_id=auth_session_id,
        user_id=user_id,
        username=username,
        role=normalize_role(role).value,
        broker=broker or "Zerodha",
        trading_mode=str(trading_mode or "PAPER").upper(),
        selected_symbols=[str(s).upper() for s in selected_symbols],
        config_updated=bool(config_updated),
        requested_at=datetime.now(timezone.utc).isoformat(),
        requested_by_ip=requested_by_ip,
        user_agent=user_agent,
        runtime_policy=normalize_runtime_policy(runtime_policy).value,
        approval_required=approval_required,
        start_reason=start_reason,
    )
