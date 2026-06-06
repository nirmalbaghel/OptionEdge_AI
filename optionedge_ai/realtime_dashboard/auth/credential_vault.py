"""Local credential-vault foundation for dashboard onboarding.

Phase 9 intentionally keeps this as a local-file foundation. It avoids
plaintext secret storage in JSON/config/audit files and exposes metadata only
for UI/reporting. The reversible protection is not a replacement for an OS
secure vault; it is a stepping stone toward Windows Credential Manager or an
OS keyring backend.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from .safe_config_writer import mask_secret


class SecretType(str, Enum):
    BROKER_ACCESS_TOKEN = "BROKER_ACCESS_TOKEN"
    TELEGRAM_BOT_TOKEN = "TELEGRAM_BOT_TOKEN"
    TELEGRAM_CHAT_ID = "TELEGRAM_CHAT_ID"
    GENERIC_SECRET = "GENERIC_SECRET"


class SecretSource(str, Enum):
    USER_INPUT = "USER_INPUT"
    CONFIG_MIGRATION = "CONFIG_MIGRATION"
    ADMIN_UPDATE = "ADMIN_UPDATE"


class SecretStatus(str, Enum):
    ACTIVE = "ACTIVE"
    ROTATED = "ROTATED"
    DELETED = "DELETED"


@dataclass(frozen=True)
class CredentialVaultConfig:
    enabled: bool = False
    path: str = "data/auth/credential_vault.json"
    mode: str = "LOCAL_FILE"
    prefer_references: bool = True
    allow_plaintext_backward_compatibility: bool = True
    audit_log_path: str = "data/logs/credential_vault_audit.jsonl"
    mask_visible_prefix: int = 4
    mask_visible_suffix: int = 4
    allow_full_chat_id_display: bool = False


@dataclass(frozen=True)
class CredentialReference:
    ref: str
    secret_key: str
    secret_type: str
    masked_value: str
    fingerprint: str

    def to_config_value(self) -> str:
        return self.ref


@dataclass
class SecretVaultRecord:
    secret_id: str
    secret_key: str
    secret_type: str
    protected_value: str
    salt: str
    created_at: str
    updated_at: str
    rotated_at: str = ""
    created_by: str = ""
    last_used_at: str = ""
    status: str = SecretStatus.ACTIVE.value
    masked_value: str = ""
    fingerprint: str = ""
    checksum: str = ""
    source: str = SecretSource.USER_INPUT.value

    def metadata_dict(self) -> dict[str, Any]:
        return {
            "secret_id": self.secret_id,
            "secret_key": self.secret_key,
            "secret_type": self.secret_type,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "rotated_at": self.rotated_at,
            "created_by": self.created_by,
            "last_used_at": self.last_used_at,
            "status": self.status,
            "masked_value": self.masked_value,
            "fingerprint": self.fingerprint,
            "checksum": self.checksum,
            "source": self.source,
        }

    def to_json_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class CredentialValidationResult:
    valid: bool
    credential_type: str
    masked_value: str = ""
    fingerprint: str = ""
    warnings: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


_SECRET_AUDIT_ACTIONS = {"CREATED", "UPDATED", "ROTATED", "DELETED", "VALIDATED"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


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


def credential_vault_config_from_settings(settings: Any) -> CredentialVaultConfig:
    return CredentialVaultConfig(
        enabled=_bool(settings.get("credential_vault.enabled", False), False),
        path=str(settings.get("credential_vault.path", "data/auth/credential_vault.json")),
        mode=str(settings.get("credential_vault.mode", "LOCAL_FILE") or "LOCAL_FILE"),
        prefer_references=_bool(settings.get("credential_vault.prefer_references", True), True),
        allow_plaintext_backward_compatibility=_bool(settings.get("credential_vault.allow_plaintext_backward_compatibility", True), True),
        audit_log_path=str(settings.get("credential_vault.audit_log_path", "data/logs/credential_vault_audit.jsonl")),
        mask_visible_prefix=max(0, _int(settings.get("credential_vault.mask_visible_prefix", 4), 4)),
        mask_visible_suffix=max(0, _int(settings.get("credential_vault.mask_visible_suffix", 4), 4)),
        allow_full_chat_id_display=_bool(settings.get("credential_vault.allow_full_chat_id_display", False), False),
    )


def _machine_key() -> bytes:
    # Deterministic local key material. This is not OS-vault grade security; it
    # avoids accidental plaintext disclosure and supports reversible local use.
    material = f"OptionEdge_AI|{os.name}|{Path.home()}".encode("utf-8", errors="ignore")
    return hashlib.sha256(material).digest()


def _keystream(salt: str, length: int) -> bytes:
    out = b""
    counter = 0
    key = _machine_key()
    while len(out) < length:
        msg = salt.encode("utf-8") + counter.to_bytes(4, "big")
        out += hmac.new(key, msg, hashlib.sha256).digest()
        counter += 1
    return out[:length]


def protect_secret(value: str, salt: str) -> str:
    raw = str(value or "").encode("utf-8")
    stream = _keystream(salt, len(raw))
    protected = bytes(a ^ b for a, b in zip(raw, stream))
    return base64.urlsafe_b64encode(protected).decode("ascii")


def unprotect_secret(protected_value: str, salt: str) -> str:
    protected = base64.urlsafe_b64decode(str(protected_value or "").encode("ascii"))
    stream = _keystream(salt, len(protected))
    raw = bytes(a ^ b for a, b in zip(protected, stream))
    return raw.decode("utf-8")


def fingerprint_secret(value: str) -> str:
    return hashlib.sha256(str(value or "").encode("utf-8")).hexdigest()[:16]


def checksum_secret(value: str) -> str:
    return hashlib.sha256(("oeai-secret:" + str(value or "")).encode("utf-8")).hexdigest()


def credential_ref(secret_key: str) -> str:
    safe = str(secret_key or "").strip()
    if not safe:
        raise ValueError("Secret key cannot be empty")
    return f"vault://{safe}"


class LocalSecretsVault:
    """File-based local secrets vault with metadata-only listing."""

    def __init__(self, path: str | Path, audit_log_path: str | Path | None = None, *, mask_visible_prefix: int = 4, mask_visible_suffix: int = 4):
        self.path = Path(path)
        self.audit_log_path = Path(audit_log_path) if audit_log_path else None
        self.mask_visible_prefix = int(mask_visible_prefix)
        self.mask_visible_suffix = int(mask_visible_suffix)

    def _load(self) -> dict[str, SecretVaultRecord]:
        if not self.path.exists():
            return {}
        raw = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        if not isinstance(raw, dict):
            return {}
        rows: dict[str, SecretVaultRecord] = {}
        for key, value in raw.items():
            if isinstance(value, dict):
                rows[str(key)] = SecretVaultRecord(**value)
        return rows

    def _save(self, rows: dict[str, SecretVaultRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps({k: r.to_json_dict() for k, r in rows.items()}, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def _audit(self, action: str, record: SecretVaultRecord, actor: str = "", *, config_reference_updated: bool = False, status: str = "OK") -> None:
        if not self.audit_log_path:
            return
        self.audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        event = {
            "event": "CREDENTIAL_" + action.upper(),
            "event_time": _now(),
            "actor": actor or record.created_by,
            "credential_type": record.secret_type,
            "action": action.upper() if action.upper() in _SECRET_AUDIT_ACTIONS else action.upper(),
            "secret_key": record.secret_key,
            "masked_value": record.masked_value,
            "fingerprint": record.fingerprint,
            "status": status,
            "config_reference_updated": bool(config_reference_updated),
        }
        with self.audit_log_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False) + "\n")

    def store_secret(self, secret_key: str, secret_value: str, secret_type: str, *, created_by: str = "", source: str = SecretSource.USER_INPUT.value) -> CredentialReference:
        if not str(secret_key or "").strip():
            raise ValueError("Secret key cannot be empty")
        if not str(secret_value or ""):
            raise ValueError("Secret value cannot be empty")
        rows = self._load()
        now = _now()
        salt = secrets.token_hex(16)
        protected = protect_secret(secret_value, salt)
        existing = rows.get(secret_key)
        record = SecretVaultRecord(
            secret_id=existing.secret_id if existing else f"sec_{secrets.token_hex(10)}",
            secret_key=secret_key,
            secret_type=str(secret_type or SecretType.GENERIC_SECRET.value),
            protected_value=protected,
            salt=salt,
            created_at=existing.created_at if existing else now,
            updated_at=now,
            created_by=created_by or (existing.created_by if existing else ""),
            status=SecretStatus.ACTIVE.value,
            masked_value=mask_secret(secret_value, self.mask_visible_prefix, self.mask_visible_suffix),
            fingerprint=fingerprint_secret(secret_value),
            checksum=checksum_secret(secret_value),
            source=str(source or SecretSource.USER_INPUT.value),
        )
        rows[secret_key] = record
        self._save(rows)
        self._audit("UPDATED" if existing else "CREATED", record, actor=created_by, config_reference_updated=True)
        return CredentialReference(credential_ref(secret_key), secret_key, record.secret_type, record.masked_value, record.fingerprint)

    def retrieve_secret(self, secret_key: str) -> str | None:
        rows = self._load()
        record = rows.get(secret_key)
        if not record or record.status == SecretStatus.DELETED.value:
            return None
        value = unprotect_secret(record.protected_value, record.salt)
        record.last_used_at = _now()
        rows[secret_key] = record
        self._save(rows)
        return value

    def rotate_secret(self, secret_key: str, new_secret_value: str, *, actor: str = "") -> CredentialReference:
        rows = self._load()
        existing = rows.get(secret_key)
        if not existing or existing.status == SecretStatus.DELETED.value:
            raise KeyError(secret_key)
        salt = secrets.token_hex(16)
        now = _now()
        existing.protected_value = protect_secret(new_secret_value, salt)
        existing.salt = salt
        existing.updated_at = now
        existing.rotated_at = now
        existing.status = SecretStatus.ACTIVE.value
        existing.masked_value = mask_secret(new_secret_value, self.mask_visible_prefix, self.mask_visible_suffix)
        existing.fingerprint = fingerprint_secret(new_secret_value)
        existing.checksum = checksum_secret(new_secret_value)
        rows[secret_key] = existing
        self._save(rows)
        self._audit("ROTATED", existing, actor=actor, config_reference_updated=True)
        return CredentialReference(credential_ref(secret_key), secret_key, existing.secret_type, existing.masked_value, existing.fingerprint)

    def delete_secret(self, secret_key: str, *, actor: str = "", hard_delete: bool = False) -> bool:
        rows = self._load()
        record = rows.get(secret_key)
        if not record:
            return False
        if hard_delete:
            rows.pop(secret_key, None)
        else:
            record.status = SecretStatus.DELETED.value
            record.protected_value = ""
            record.salt = ""
            record.updated_at = _now()
            rows[secret_key] = record
        self._save(rows)
        self._audit("DELETED", record, actor=actor, config_reference_updated=True)
        return True

    def list_secret_metadata(self) -> list[dict[str, Any]]:
        return [record.metadata_dict() for record in self._load().values()]

    def get_metadata(self, secret_key: str) -> dict[str, Any] | None:
        record = self._load().get(secret_key)
        return record.metadata_dict() if record else None


class BrokerCredentialValidator:
    def validate_zerodha(self, *, broker: str, access_token: str) -> CredentialValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        token = str(access_token or "").strip()
        if str(broker or "").strip().lower() != "zerodha":
            errors.append("Only Zerodha broker credentials are supported in this phase.")
        if not token:
            errors.append("Access token/access code is required.")
        lower = token.lower()
        if lower in {"your_access_token", "access_token", "token", "placeholder", "demo", "test", "123456"}:
            errors.append("Placeholder/default access token is not allowed.")
        if token and len(token) < 8:
            errors.append("Access token/access code length looks too short.")
        if token and any(ch.isspace() for ch in token):
            warnings.append("Access token contains whitespace; please verify before saving.")
        return CredentialValidationResult(
            valid=not errors,
            credential_type=SecretType.BROKER_ACCESS_TOKEN.value,
            masked_value=mask_secret(token),
            fingerprint=fingerprint_secret(token) if token else "",
            warnings=warnings,
            errors=errors,
        )


class TelegramCredentialValidator:
    def validate(self, *, bot_token: str, chat_id: str) -> dict[str, CredentialValidationResult]:
        bot = str(bot_token or "").strip()
        chat = str(chat_id or "").strip()
        bot_errors: list[str] = []
        chat_errors: list[str] = []
        if not bot:
            bot_errors.append("Telegram bot token is required.")
        if not chat:
            chat_errors.append("Telegram chat ID is required.")
        if bot.lower() in {"telegram_bot_token", "bot_token", "token", "placeholder", "demo", "test"}:
            bot_errors.append("Placeholder/default Telegram bot token is not allowed.")
        if chat.lower() in {"telegram_chat_id", "chat_id", "placeholder", "demo", "test"}:
            chat_errors.append("Placeholder/default Telegram chat ID is not allowed.")
        # Common bot token format is digits:secret. Keep format-only and no API call.
        if bot and (":" not in bot or len(bot.split(":", 1)[0]) < 6 or len(bot.split(":", 1)[1]) < 12):
            bot_errors.append("Telegram bot token format looks invalid.")
        if chat and not (chat.lstrip("-").isdigit() and len(chat.lstrip("-")) >= 5):
            chat_errors.append("Telegram chat ID format looks invalid.")
        return {
            "bot_token": CredentialValidationResult(
                valid=not bot_errors,
                credential_type=SecretType.TELEGRAM_BOT_TOKEN.value,
                masked_value=mask_secret(bot),
                fingerprint=fingerprint_secret(bot) if bot else "",
                errors=bot_errors,
            ),
            "chat_id": CredentialValidationResult(
                valid=not chat_errors,
                credential_type=SecretType.TELEGRAM_CHAT_ID.value,
                masked_value=mask_secret(chat),
                fingerprint=fingerprint_secret(chat) if chat else "",
                errors=chat_errors,
            ),
        }
