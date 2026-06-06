"""Persistent local auth-session token store.

Session tokens are returned once to the caller and only SHA-256 token hashes are
stored on disk. This module is dashboard-auth only and has no broker/Kite/order
imports or side effects.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .safe_config_writer import mask_secret


@dataclass
class LocalAuthSessionRecord:
    auth_session_id: str
    user_id: str
    username: str
    role: str
    token_hash: str
    created_at: str
    expires_at: str
    revoked_at: str = ""
    last_validated_at: str = ""
    runtime_session_id: str = ""

    def is_active(self) -> bool:
        if self.revoked_at:
            return False
        try:
            return datetime.fromisoformat(self.expires_at) > datetime.now(timezone.utc)
        except ValueError:
            return False


def hash_session_token(token: str) -> str:
    return hashlib.sha256((token or "").encode("utf-8")).hexdigest()


class LocalAuthSessionStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _load(self) -> list[LocalAuthSessionRecord]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
        return [LocalAuthSessionRecord(**row) for row in raw]

    def _save(self, records: list[LocalAuthSessionRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps([asdict(r) for r in records], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def create_session_token(
        self,
        *,
        user_id: str,
        username: str,
        role: str,
        ttl_minutes: int = 480,
        runtime_session_id: str = "",
    ) -> tuple[str, LocalAuthSessionRecord]:
        token = secrets.token_urlsafe(48)
        now = datetime.now(timezone.utc)
        record = LocalAuthSessionRecord(
            auth_session_id=f"auth_{secrets.token_hex(10)}",
            user_id=user_id,
            username=username,
            role=role,
            token_hash=hash_session_token(token),
            created_at=now.isoformat(),
            expires_at=(now + timedelta(minutes=max(1, int(ttl_minutes)))).isoformat(),
            runtime_session_id=runtime_session_id,
        )
        rows = self._load()
        rows.append(record)
        self._save(rows)
        return token, record

    def validate_session_token(self, token: str) -> LocalAuthSessionRecord | None:
        token_hash = hash_session_token(token)
        rows = self._load()
        matched: LocalAuthSessionRecord | None = None
        for row in rows:
            if hmac.compare_digest(row.token_hash, token_hash):
                if row.is_active():
                    row.last_validated_at = datetime.now(timezone.utc).isoformat()
                    matched = row
                elif not row.revoked_at:
                    row.revoked_at = datetime.now(timezone.utc).isoformat()
                break
        self._save(rows)
        return matched

    def expire_session_token(self, token: str) -> bool:
        token_hash = hash_session_token(token)
        rows = self._load()
        changed = False
        for row in rows:
            if hmac.compare_digest(row.token_hash, token_hash):
                row.expires_at = datetime.now(timezone.utc).isoformat()
                changed = True
                break
        if changed:
            self._save(rows)
        return changed

    def revoke_session_token(self, token: str) -> bool:
        token_hash = hash_session_token(token)
        return self.revoke_session_hash(token_hash)

    def revoke_session_hash(self, token_hash: str) -> bool:
        rows = self._load()
        changed = False
        for row in rows:
            if hmac.compare_digest(row.token_hash, token_hash):
                row.revoked_at = datetime.now(timezone.utc).isoformat()
                changed = True
                break
        if changed:
            self._save(rows)
        return changed

    def list_active_sessions_by_user(self, user_id: str) -> list[dict[str, Any]]:
        safe: list[dict[str, Any]] = []
        for row in self._load():
            if row.user_id != user_id or not row.is_active():
                continue
            data = asdict(row)
            data["token_hash"] = mask_secret(row.token_hash)
            safe.append(data)
        return safe

    def token_hashes(self) -> list[str]:
        return [r.token_hash for r in self._load()]
