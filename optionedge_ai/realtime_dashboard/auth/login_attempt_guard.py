"""Local login attempt throttling/lockout foundation."""
from __future__ import annotations

import hashlib
import json
import os
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .session_runtime_manager import RuntimeSession, SessionAuditLogger


@dataclass
class LoginAttemptRecord:
    username_hash: str
    failed_count: int = 0
    first_failed_at: str = ""
    last_failed_at: str = ""
    locked_until: str = ""


def _user_hash(username: str) -> str:
    return hashlib.sha256((username or "").strip().lower().encode("utf-8")).hexdigest()


class LoginAttemptGuard:
    public_failure_message = "Invalid credentials or access is temporarily unavailable."

    def __init__(self, path: str | Path, audit_logger: SessionAuditLogger | None = None):
        self.path = Path(path)
        self.audit_logger = audit_logger

    def _load(self) -> list[LoginAttemptRecord]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
        return [LoginAttemptRecord(**row) for row in raw]

    def _save(self, records: list[LoginAttemptRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps([asdict(r) for r in records], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def _record_for(self, username: str, rows: list[LoginAttemptRecord]) -> LoginAttemptRecord:
        uh = _user_hash(username)
        for row in rows:
            if row.username_hash == uh:
                return row
        row = LoginAttemptRecord(username_hash=uh)
        rows.append(row)
        return row

    def is_locked(self, username: str) -> bool:
        rows = self._load()
        rec = self._record_for(username, rows)
        if not rec.locked_until:
            return False
        try:
            locked = datetime.fromisoformat(rec.locked_until) > datetime.now(timezone.utc)
        except ValueError:
            locked = False
        if not locked and rec.locked_until:
            rec.locked_until = ""
            rec.failed_count = 0
            self._save(rows)
        return locked

    def record_failed_attempt(
        self,
        username: str,
        *,
        max_failures: int = 5,
        lockout_minutes: int = 15,
        ip_address: str = "",
    ) -> LoginAttemptRecord:
        rows = self._load()
        rec = self._record_for(username, rows)
        now = datetime.now(timezone.utc)
        if not rec.first_failed_at:
            rec.first_failed_at = now.isoformat()
        rec.last_failed_at = now.isoformat()
        rec.failed_count += 1
        if rec.failed_count >= max(1, int(max_failures)):
            rec.locked_until = (now + timedelta(minutes=max(1, int(lockout_minutes)))).isoformat()
            self._audit("AUTH_LOCKOUT_TRIGGERED", username=username, ip_address=ip_address, extra={"failed_count": rec.failed_count})
        else:
            self._audit("AUTH_LOGIN_FAILED", username=username, ip_address=ip_address, extra={"failed_count": rec.failed_count})
        self._save(rows)
        return rec

    def record_success(self, username: str, *, ip_address: str = "") -> None:
        rows = self._load()
        uh = _user_hash(username)
        rows = [row for row in rows if row.username_hash != uh]
        self._save(rows)
        self._audit("AUTH_LOGIN_SUCCESS", username=username, ip_address=ip_address)

    def _audit(self, event_type: str, *, username: str, ip_address: str = "", extra: dict[str, Any] | None = None) -> None:
        if not self.audit_logger:
            return
        pseudo = RuntimeSession(
            session_id="auth_attempt",
            user_id="",
            username=username.strip().lower(),
            role="UNKNOWN",
            login_time=datetime.now(timezone.utc).isoformat(),
            ip_address=ip_address,
            background_process_cleanup_status="AUTH_ATTEMPT_ONLY",
        )
        self.audit_logger.write(event_type, pseudo, extra=extra or {})
