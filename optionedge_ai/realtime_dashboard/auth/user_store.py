"""JSON-backed dashboard user store foundation.

No default/fake users are created. The first-admin bootstrap flag is true only
when the store has no ADMIN account.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .rbac import DashboardRole, normalize_role
from .password_policy import validate_password_policy
from .auth_config import PasswordPolicyConfig


@dataclass
class RegistrationRequest:
    display_name: str
    username: str
    password: str
    confirm_password: str
    broker: str = "Zerodha"
    access_code: str = ""
    kite_api_key: str = ""
    kite_api_secret: str = ""
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    default_mode: str = "PAPER"
    selected_symbols: str = "NIFTY,BANKNIFTY"
    requested_role: str = "TRADER"


@dataclass
class DashboardUser:
    user_id: str
    display_name: str
    username: str
    role: str
    status: str = "PENDING_APPROVAL"
    broker: str = "Zerodha"
    password_hash: str = ""
    password_salt: str = ""
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_login: str = ""
    approved_by: str = ""

    def public_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("password_hash", None)
        data.pop("password_salt", None)
        return data


def _hash_password(password: str, salt_hex: str | None = None) -> tuple[str, str]:
    salt = bytes.fromhex(salt_hex) if salt_hex else os.urandom(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 160_000)
    return digest.hex(), salt.hex()


class UserStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _load(self) -> list[DashboardUser]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
        return [DashboardUser(**row) for row in raw]

    def _save(self, users: list[DashboardUser]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps([asdict(u) for u in users], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def list_users(self) -> list[dict[str, Any]]:
        return [u.public_dict() for u in self._load()]

    def has_admin(self) -> bool:
        return any(normalize_role(u.role) == DashboardRole.ADMIN for u in self._load())

    def needs_first_admin_bootstrap(self) -> bool:
        return not self.has_admin()

    def register(self, request: RegistrationRequest, first_admin_bootstrap: bool | None = None, password_policy: PasswordPolicyConfig | None = None) -> DashboardUser:
        display_name = request.display_name.strip()
        username = request.username.strip().lower()
        if not display_name:
            raise ValueError("Display name is required")
        if not username:
            raise ValueError("Username is required")
        policy_result = validate_password_policy(request.password, username=username, policy=password_policy)
        if not policy_result.accepted:
            raise ValueError(" ".join(policy_result.reasons))
        if request.password != request.confirm_password:
            raise ValueError("Password confirmation does not match")
        users = self._load()
        if any(u.username.lower() == username for u in users):
            raise ValueError("Username already exists")
        bootstrap = self.needs_first_admin_bootstrap() if first_admin_bootstrap is None else bool(first_admin_bootstrap)
        role = DashboardRole.ADMIN.value if bootstrap else normalize_role(request.requested_role).value
        status = "ACTIVE" if bootstrap else "PENDING_APPROVAL"
        password_hash, salt = _hash_password(request.password)
        user = DashboardUser(
            user_id=f"usr_{secrets.token_hex(8)}",
            display_name=display_name,
            username=username,
            role=role,
            status=status,
            broker=request.broker or "Zerodha",
            password_hash=password_hash,
            password_salt=salt,
        )
        users.append(user)
        self._save(users)
        return user


    def get_by_username(self, username: str) -> DashboardUser | None:
        username_norm = (username or "").strip().lower()
        if not username_norm:
            return None
        for user in self._load():
            if user.username.lower() == username_norm:
                return user
        return None

    def authenticate(self, username: str, password: str) -> DashboardUser | None:
        username_norm = username.strip().lower()
        users = self._load()
        for user in users:
            if user.username.lower() != username_norm or user.status != "ACTIVE":
                continue
            digest, _ = _hash_password(password, user.password_salt)
            if hmac.compare_digest(digest, user.password_hash):
                user.last_login = datetime.now(timezone.utc).isoformat()
                self._save(users)
                return user
        return None
