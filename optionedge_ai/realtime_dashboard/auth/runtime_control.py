"""Dashboard runtime control panel and graceful-shutdown UX foundation.

Phase 10 is deliberately dashboard-safe. This module models runtime status,
shutdown stages, role behaviour and payloads without importing broker/Kite,
Telegram, order execution modules, raw ``main.py`` or the decision pipeline.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any

from .rbac import DashboardRole, normalize_role
from .runtime_binding import ControlledRuntimeAdapter, RuntimeBindingConfig, RuntimeBindingRecord


class RuntimeLifecycleStatus(str, Enum):
    NOT_BOUND = "NOT_BOUND"
    READY = "READY"
    RUNNING = "RUNNING"
    DRY_RUN_ONLY = "DRY_RUN_ONLY"
    STOPPING = "STOPPING"
    STOPPED = "STOPPED"
    FAILED = "FAILED"


class GracefulShutdownStage(str, Enum):
    STOP_REQUESTED = "STOP_REQUESTED"
    MARKET_SCAN_STOPPING = "MARKET_SCAN_STOPPING"
    WEBSOCKET_STOPPING = "WEBSOCKET_STOPPING"
    BACKGROUND_WORKERS_STOPPING = "BACKGROUND_WORKERS_STOPPING"
    LOGS_FLUSHING = "LOGS_FLUSHING"
    SESSION_CLOSING = "SESSION_CLOSING"
    STOPPED = "STOPPED"
    FORCE_STOP_REQUIRED = "FORCE_STOP_REQUIRED"
    STOP_FAILED = "STOP_FAILED"


SHUTDOWN_STAGE_ORDER: tuple[GracefulShutdownStage, ...] = (
    GracefulShutdownStage.STOP_REQUESTED,
    GracefulShutdownStage.MARKET_SCAN_STOPPING,
    GracefulShutdownStage.WEBSOCKET_STOPPING,
    GracefulShutdownStage.BACKGROUND_WORKERS_STOPPING,
    GracefulShutdownStage.LOGS_FLUSHING,
    GracefulShutdownStage.SESSION_CLOSING,
    GracefulShutdownStage.STOPPED,
    GracefulShutdownStage.FORCE_STOP_REQUIRED,
    GracefulShutdownStage.STOP_FAILED,
)


@dataclass
class RuntimeLifecycleStatusModel:
    runtime_session_id: str = ""
    auth_session_id: str = ""
    username: str = ""
    role: str = "VIEWER"
    status: str = RuntimeLifecycleStatus.NOT_BOUND.value
    trading_mode: str = ""
    selected_symbols: list[str] = field(default_factory=list)
    started_at: str = ""
    stopped_at: str = ""
    stop_reason: str = ""
    cleanup_status: str = "NOT_BOUND"
    graceful_stop_requested: bool = False
    force_stop_required: bool = False
    background_workers_status: str = "NOT_BOUND"
    websocket_status: str = "NOT_BOUND"
    log_flush_status: str = "NOT_BOUND"
    audit_status: str = "NOT_BOUND"
    safety_message: str = "No runtime is bound to this dashboard session."
    runtime_policy: str = "disabled"
    runtime_bound: bool = False
    start_after_login: bool = False
    market_scan_started: bool = False
    developer_flow_preserved: bool = True
    broker_order_call: bool = False
    raw_main_py_launched: bool = False
    telegram_api_call: bool = False
    decision_recompute_from_dashboard: bool = False

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RuntimeControlPayload:
    status: str
    role: str
    can_view: bool
    can_stop: bool
    runtime: RuntimeLifecycleStatusModel
    shutdown_stages: list[dict[str, str]]
    audit_rows: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    safety_contract: dict[str, bool] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["runtime"] = self.runtime.to_dict()
        return data


def role_can_view_runtime_control(role: str | DashboardRole | None) -> bool:
    return normalize_role(role) in {DashboardRole.ADMIN, DashboardRole.TRADER, DashboardRole.DEVELOPER_SUPPORT}


def role_can_stop_runtime(role: str | DashboardRole | None, *, owner_username: str = "", requester_username: str = "") -> bool:
    normalized = normalize_role(role)
    if normalized == DashboardRole.ADMIN:
        return True
    if normalized == DashboardRole.TRADER and owner_username and requester_username:
        return owner_username == requester_username
    return False


def normalize_runtime_lifecycle_status(value: Any) -> RuntimeLifecycleStatus:
    raw = str(value or "NOT_BOUND").strip().upper()
    aliases = {
        "NOT_STARTED": RuntimeLifecycleStatus.NOT_BOUND,
        "ACTIVE": RuntimeLifecycleStatus.RUNNING,
        "CONTROLLED_RUNTIME_BOUND": RuntimeLifecycleStatus.RUNNING,
        "GRACEFUL_STOPPED": RuntimeLifecycleStatus.STOPPED,
        "FORCE_STOP_ATTEMPTED": RuntimeLifecycleStatus.FAILED,
    }
    if raw in aliases:
        return aliases[raw]
    try:
        return RuntimeLifecycleStatus(raw)
    except ValueError:
        return RuntimeLifecycleStatus.FAILED if "FAIL" in raw or "ERROR" in raw else RuntimeLifecycleStatus.NOT_BOUND


def shutdown_stage_rows(current_status: str = "NOT_BOUND", *, stop_requested: bool = False, failed: bool = False) -> list[dict[str, str]]:
    lifecycle = normalize_runtime_lifecycle_status(current_status)
    rows: list[dict[str, str]] = []
    for stage in SHUTDOWN_STAGE_ORDER:
        state = "PENDING"
        if lifecycle == RuntimeLifecycleStatus.NOT_BOUND:
            state = "NOT_APPLICABLE"
        elif failed and stage == GracefulShutdownStage.STOP_FAILED:
            state = "FAILED"
        elif lifecycle == RuntimeLifecycleStatus.STOPPED and stage != GracefulShutdownStage.FORCE_STOP_REQUIRED and stage != GracefulShutdownStage.STOP_FAILED:
            state = "DONE"
        elif stop_requested and stage in {
            GracefulShutdownStage.STOP_REQUESTED,
            GracefulShutdownStage.MARKET_SCAN_STOPPING,
            GracefulShutdownStage.WEBSOCKET_STOPPING,
            GracefulShutdownStage.BACKGROUND_WORKERS_STOPPING,
            GracefulShutdownStage.LOGS_FLUSHING,
            GracefulShutdownStage.SESSION_CLOSING,
        }:
            state = "IN_PROGRESS" if lifecycle == RuntimeLifecycleStatus.STOPPING else "READY"
        elif lifecycle in {RuntimeLifecycleStatus.RUNNING, RuntimeLifecycleStatus.DRY_RUN_ONLY, RuntimeLifecycleStatus.READY} and stage == GracefulShutdownStage.STOP_REQUESTED:
            state = "READY"
        if stage == GracefulShutdownStage.FORCE_STOP_REQUIRED and not failed:
            state = "ONLY_IF_GRACEFUL_FAILS"
        rows.append({"stage": stage.value, "state": state})
    return rows


def lifecycle_from_binding(
    record: RuntimeBindingRecord | dict[str, Any] | None,
    *,
    config: RuntimeBindingConfig | None = None,
    auth_session_valid: bool = False,
    developer_flow_preserved: bool = True,
) -> RuntimeLifecycleStatusModel:
    if record is None:
        return RuntimeLifecycleStatusModel(
            status=RuntimeLifecycleStatus.NOT_BOUND.value,
            developer_flow_preserved=developer_flow_preserved,
            start_after_login=bool(config.start_after_login) if config else False,
            runtime_policy=(config.policy.value if config else "disabled"),
            safety_message=(
                "Runtime binding is disabled or no runtime is bound. Old developer dashboard flow is preserved."
                if developer_flow_preserved
                else "No runtime is bound to the authenticated session."
            ),
        )
    data = record.to_dict() if hasattr(record, "to_dict") else dict(record)
    status = normalize_runtime_lifecycle_status(data.get("runtime_status"))
    cleanup = str(data.get("cleanup_status") or ("ACTIVE" if status in {RuntimeLifecycleStatus.RUNNING, RuntimeLifecycleStatus.DRY_RUN_ONLY} else ""))
    return RuntimeLifecycleStatusModel(
        runtime_session_id=str(data.get("runtime_session_id", "")),
        auth_session_id=str(data.get("auth_session_id", "")),
        username=str(data.get("username", "")),
        role=normalize_role(data.get("role")).value,
        status=status.value,
        trading_mode=str(data.get("trading_mode", "")),
        selected_symbols=[str(s) for s in data.get("selected_symbols", []) if str(s).upper() in {"NIFTY", "BANKNIFTY"}],
        started_at=str(data.get("started_at", "")),
        stopped_at=str(data.get("stopped_at", "")),
        stop_reason=str(data.get("stop_reason", "")),
        cleanup_status=cleanup or "UNKNOWN",
        graceful_stop_requested=status in {RuntimeLifecycleStatus.STOPPING, RuntimeLifecycleStatus.STOPPED},
        force_stop_required="FORCE" in cleanup.upper() or status == RuntimeLifecycleStatus.FAILED,
        background_workers_status="STOPPED" if status == RuntimeLifecycleStatus.STOPPED else ("RUNNING" if status in {RuntimeLifecycleStatus.RUNNING, RuntimeLifecycleStatus.DRY_RUN_ONLY} else status.value),
        websocket_status="STOPPED" if status == RuntimeLifecycleStatus.STOPPED else ("NOT_STARTED" if status == RuntimeLifecycleStatus.NOT_BOUND else "CONTROLLED_BY_RUNTIME"),
        log_flush_status="FLUSHED" if status == RuntimeLifecycleStatus.STOPPED else ("PENDING" if status in {RuntimeLifecycleStatus.RUNNING, RuntimeLifecycleStatus.DRY_RUN_ONLY} else "NOT_BOUND"),
        audit_status="RECORDED" if auth_session_valid or data.get("auth_session_id") else "NO_AUTH_SESSION",
        safety_message="Controlled runtime binding only. No raw main.py launch, broker/Kite/Telegram call, order placement, or decision recompute from this page.",
        runtime_policy=str(data.get("runtime_policy") or (config.policy.value if config else "disabled")),
        runtime_bound=bool(data.get("runtime_bound", True)),
        start_after_login=bool(config.start_after_login) if config else False,
        market_scan_started=status == RuntimeLifecycleStatus.RUNNING,
        developer_flow_preserved=developer_flow_preserved,
    )


def runtime_control_payload(
    *,
    adapter: ControlledRuntimeAdapter | None,
    auth_session_id: str = "",
    requester_role: str | DashboardRole | None = None,
    requester_username: str = "",
    auth_session_valid: bool = False,
    developer_flow_preserved: bool = True,
    audit_rows: list[dict[str, Any]] | None = None,
) -> RuntimeControlPayload:
    role = normalize_role(requester_role)
    record: RuntimeBindingRecord | None = None
    if adapter and auth_session_id:
        status_payload = adapter.runtime_status(auth_session_id)
        if status_payload.get("runtime_bound"):
            record = adapter.binding_store.get_by_auth_session(auth_session_id)
    model = lifecycle_from_binding(
        record,
        config=adapter.config if adapter else None,
        auth_session_valid=auth_session_valid,
        developer_flow_preserved=developer_flow_preserved,
    )
    can_view = role_can_view_runtime_control(role)
    can_stop = role_can_stop_runtime(role, owner_username=model.username, requester_username=requester_username)
    warnings: list[str] = []
    if not (adapter and adapter.config.enabled):
        warnings.append("RUNTIME_BINDING_DISABLED")
    if not model.runtime_bound:
        warnings.append("NO_RUNTIME_BOUND")
    if role == DashboardRole.VIEWER:
        warnings.append("VIEWER_READ_ONLY_RUNTIME_CONTROL")
    return RuntimeControlPayload(
        status="OK" if can_view else "FORBIDDEN",
        role=role.value,
        can_view=can_view,
        can_stop=can_stop,
        runtime=model,
        shutdown_stages=shutdown_stage_rows(model.status, stop_requested=model.graceful_stop_requested, failed=model.force_stop_required),
        audit_rows=audit_rows or [],
        warnings=warnings,
        safety_contract={
            "broker_order_call": False,
            "kite_call": False,
            "telegram_api_call": False,
            "raw_main_py_launched": False,
            "decision_recompute_from_dashboard": False,
        },
    )


def runtime_control_audit_row(event_type: str, *, username: str = "", role: str = "", runtime_session_id: str = "", status: str = "", detail: str = "") -> dict[str, Any]:
    return {
        "event_time": datetime.now(timezone.utc).isoformat(),
        "event_type": event_type,
        "username": username,
        "role": normalize_role(role).value,
        "runtime_session_id": runtime_session_id,
        "status": status,
        "detail": detail,
    }
