"""Runtime session and audit foundation for dashboard login flow.

The manager does not directly run raw main.py. A controlled callback can be
provided by a future phase to start market scanning. Without that callback the
session is created safely and records that runtime start is not wired yet.
"""
from __future__ import annotations

import json
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Callable, Iterable

from .rbac import normalize_role
from .safe_config_writer import mask_secret


@dataclass
class RuntimeSession:
    session_id: str
    user_id: str
    username: str
    role: str
    login_time: str
    logout_time: str = ""
    logout_type: str = ""
    ip_address: str = ""
    browser_user_agent: str = ""
    broker_selected: str = "Zerodha"
    mode_selected: str = "PAPER"
    config_updated: bool = False
    market_scan_started: bool = False
    market_scan_stopped: bool = False
    background_process_cleanup_status: str = "NOT_STARTED"
    last_heartbeat: str = ""
    status: str = "ACTIVE"
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return asdict(self)


class SessionAuditLogger:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        self.last_write_error: str = ""

    def write(self, event_type: str, session: RuntimeSession, extra: dict | None = None) -> None:
        payload = {
            "event_type": event_type,
            "logged_at": datetime.now(timezone.utc).isoformat(),
            **session.to_dict(),
        }
        if extra:
            payload.update(extra)
        payload = self._mask_payload(payload)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")
            self.last_write_error = ""
        except OSError as exc:
            self.last_write_error = f"{exc.__class__.__name__}: {exc}"

    def _mask_payload(self, payload: dict) -> dict:
        def clean(key, value):
            lower = str(key).lower()
            if isinstance(value, dict):
                return {k: clean(k, v) for k, v in value.items()}
            if isinstance(value, list):
                return [clean(key, v) for v in value]
            if any(h in lower for h in ("token", "secret", "password", "api_key", "chat_id", "access")):
                return mask_secret(value)
            return value
        return {k: clean(k, v) for k, v in payload.items()}

    def read_events(self) -> list[dict]:
        if not self.path.exists():
            return []
        rows = []
        for line in self.path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
        return rows


class SessionRuntimeManager:
    def __init__(
        self,
        audit_logger: SessionAuditLogger,
        runtime_start_callback: Callable[[RuntimeSession], object] | None = None,
        graceful_stop_callbacks: Iterable[Callable[[RuntimeSession], object]] | None = None,
        force_stop_callback: Callable[[RuntimeSession], object] | None = None,
    ):
        self.audit_logger = audit_logger
        self.runtime_start_callback = runtime_start_callback
        self.graceful_stop_callbacks = list(graceful_stop_callbacks or [])
        self.force_stop_callback = force_stop_callback
        self.sessions: dict[str, RuntimeSession] = {}

    def create_session(
        self,
        user_id: str,
        username: str,
        role: str,
        ip_address: str = "",
        browser_user_agent: str = "",
        broker_selected: str = "Zerodha",
        mode_selected: str = "PAPER",
        config_updated: bool = False,
        start_market_scan: bool = True,
    ) -> RuntimeSession:
        session = RuntimeSession(
            session_id=f"ses_{secrets.token_hex(10)}",
            user_id=user_id,
            username=username,
            role=normalize_role(role).value,
            login_time=datetime.now(timezone.utc).isoformat(),
            ip_address=ip_address,
            browser_user_agent=browser_user_agent,
            broker_selected=broker_selected,
            mode_selected=mode_selected,
            config_updated=config_updated,
            last_heartbeat=datetime.now(timezone.utc).isoformat(),
        )
        if start_market_scan and self.runtime_start_callback:
            result = self.runtime_start_callback(session)
            session.market_scan_started = True
            session.background_process_cleanup_status = "RUNTIME_STARTED"
            session.notes.append(f"runtime_start_callback={result!r}")
        elif start_market_scan:
            session.market_scan_started = False
            session.background_process_cleanup_status = "RUNTIME_START_CALLBACK_NOT_CONFIGURED"
            session.notes.append("Raw main.py was not launched from browser login. Controlled runtime callback is not wired in this foundation phase.")
        self.sessions[session.session_id] = session
        self.audit_logger.write("LOGIN", session)
        self.audit_logger.write("AUTH_SESSION_CREATED", session)
        return session

    def heartbeat(self, session_id: str) -> RuntimeSession | None:
        session = self.sessions.get(session_id)
        if not session or session.status != "ACTIVE":
            return None
        session.last_heartbeat = datetime.now(timezone.utc).isoformat()
        self.audit_logger.write("HEARTBEAT", session)
        self.audit_logger.write("AUTH_SESSION_VALIDATED", session)
        return session

    def logout(self, session_id: str, logout_type: str = "MANUAL", force_after_graceful: bool = True) -> RuntimeSession | None:
        session = self.sessions.get(session_id)
        if not session:
            return None
        cleanup_notes: list[str] = []
        graceful_ok = True
        for callback in self.graceful_stop_callbacks:
            try:
                cleanup_notes.append(f"graceful={callback(session)!r}")
            except Exception as exc:  # pragma: no cover - defensive audit path
                graceful_ok = False
                cleanup_notes.append(f"graceful_error={exc}")
        if not graceful_ok and force_after_graceful and self.force_stop_callback:
            try:
                cleanup_notes.append(f"force={self.force_stop_callback(session)!r}")
            except Exception as exc:  # pragma: no cover
                cleanup_notes.append(f"force_error={exc}")
        session.market_scan_stopped = session.market_scan_started and graceful_ok
        session.background_process_cleanup_status = "GRACEFUL_STOPPED" if graceful_ok else "FORCE_STOP_ATTEMPTED"
        session.logout_time = datetime.now(timezone.utc).isoformat()
        session.logout_type = logout_type
        session.status = "CLOSED"
        session.notes.extend(cleanup_notes)
        self.audit_logger.write("LOGOUT", session)
        self.audit_logger.write("AUTH_LOGOUT", session)
        return session

    def expire_inactive_sessions(self, heartbeat_timeout_seconds: int = 30) -> list[RuntimeSession]:
        expired: list[RuntimeSession] = []
        threshold = datetime.now(timezone.utc) - timedelta(seconds=heartbeat_timeout_seconds)
        for session in list(self.sessions.values()):
            if session.status != "ACTIVE":
                continue
            last = datetime.fromisoformat(session.last_heartbeat)
            if last < threshold:
                closed = self.logout(session.session_id, logout_type="BROWSER_CLOSE", force_after_graceful=True)
                if closed:
                    self.audit_logger.write("AUTO_LOGOUT_BROWSER_CLOSED", closed)
                    expired.append(closed)
        return expired
