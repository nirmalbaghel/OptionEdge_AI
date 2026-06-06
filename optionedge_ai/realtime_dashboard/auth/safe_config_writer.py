"""Safe YAML config update workflow for dashboard onboarding.

The updater validates input, masks secrets for audit, backs up the current YAML,
writes a temporary YAML file, validates it can be parsed, then atomically
replaces the original. It never returns full secrets in logs/results.
"""
from __future__ import annotations

import json
import os
import shutil
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml


SENSITIVE_KEY_PARTS = ("token", "secret", "password", "access_code", "access_token", "api_key", "chat_id")


def mask_secret(value: object, visible_prefix: int = 4, visible_suffix: int = 4) -> str:
    text = "" if value is None else str(value)
    if not text:
        return ""
    if len(text) <= visible_prefix + visible_suffix + 3:
        return "***"
    return f"{text[:visible_prefix]}...{text[-visible_suffix:]}"


def _is_sensitive(key: str) -> bool:
    k = key.lower()
    return any(part in k for part in SENSITIVE_KEY_PARTS)


def _set_nested(data: dict[str, Any], dotted_key: str, value: Any) -> None:
    cur = data
    parts = [p for p in dotted_key.split(".") if p]
    if not parts:
        raise ValueError("Config key cannot be empty")
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


@dataclass
class ConfigUpdateResult:
    status: str
    config_path: str
    backup_path: str
    temp_path: str
    actor: str
    masked_updates: dict[str, Any]
    warnings: list[str] = field(default_factory=list)
    updated_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def to_audit_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "config_path": self.config_path,
            "backup_path": self.backup_path,
            "actor": self.actor,
            "masked_updates": self.masked_updates,
            "warnings": self.warnings,
            "updated_at": self.updated_at,
        }


class SafeYamlConfigUpdater:
    def __init__(self, config_path: str | Path):
        self.config_path = Path(config_path)

    def build_onboarding_updates_with_vault(
        self,
        *,
        broker: str,
        access_code: str,
        telegram_bot_token: str,
        telegram_chat_id: str,
        actor: str,
        vault_config: Any | None = None,
        vault: Any | None = None,
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """Build onboarding updates using vault refs when enabled.

        Returns ``(updates, credential_report)``. The report is safe for UI/audit
        and contains masked values only. Plaintext backward compatibility is
        preserved when vault is disabled.
        """
        from .credential_vault import (
            BrokerCredentialValidator,
            CredentialVaultConfig,
            LocalSecretsVault,
            SecretSource,
            SecretType,
            TelegramCredentialValidator,
        )

        broker_norm = str(broker or "").strip() or "Zerodha"
        broker_result = BrokerCredentialValidator().validate_zerodha(broker=broker_norm, access_token=access_code)
        telegram_results = TelegramCredentialValidator().validate(bot_token=telegram_bot_token, chat_id=telegram_chat_id)
        errors = list(broker_result.errors) + telegram_results["bot_token"].errors + telegram_results["chat_id"].errors
        if errors:
            raise ValueError("Credential validation failed: " + "; ".join(errors))

        cfg = vault_config or CredentialVaultConfig()
        report: dict[str, Any] = {
            "vault_enabled": bool(getattr(cfg, "enabled", False)),
            "prefer_references": bool(getattr(cfg, "prefer_references", True)),
            "broker": broker_result.to_dict(),
            "telegram_bot_token": telegram_results["bot_token"].to_dict(),
            "telegram_chat_id": telegram_results["chat_id"].to_dict(),
            "warnings": [
                "Credential validation is format-only; no broker/Telegram API call was made.",
            ],
        }
        if getattr(cfg, "enabled", False) and getattr(cfg, "prefer_references", True):
            v = vault or LocalSecretsVault(
                getattr(cfg, "path", "data/auth/credential_vault.json"),
                getattr(cfg, "audit_log_path", None),
                mask_visible_prefix=getattr(cfg, "mask_visible_prefix", 4),
                mask_visible_suffix=getattr(cfg, "mask_visible_suffix", 4),
            )
            access_ref = v.store_secret(
                "broker.zerodha.access_token",
                str(access_code or ""),
                SecretType.BROKER_ACCESS_TOKEN.value,
                created_by=actor,
                source=SecretSource.USER_INPUT.value,
            )
            bot_ref = v.store_secret(
                "notifications.telegram.bot_token",
                str(telegram_bot_token or ""),
                SecretType.TELEGRAM_BOT_TOKEN.value,
                created_by=actor,
                source=SecretSource.USER_INPUT.value,
            )
            chat_ref = v.store_secret(
                "notifications.telegram.chat_id",
                str(telegram_chat_id or ""),
                SecretType.TELEGRAM_CHAT_ID.value,
                created_by=actor,
                source=SecretSource.USER_INPUT.value,
            )
            updates = {
                "broker.name": "zerodha",
                "broker.access_token_ref": access_ref.to_config_value(),
                "notifications.telegram.bot_token_ref": bot_ref.to_config_value(),
                "notifications.telegram.chat_id_ref": chat_ref.to_config_value(),
            }
            report["stored_in_local_vault"] = True
            report["credential_references"] = {
                "broker.access_token_ref": access_ref.ref,
                "notifications.telegram.bot_token_ref": bot_ref.ref,
                "notifications.telegram.chat_id_ref": chat_ref.ref,
            }
            report["masked_saved_credentials"] = {
                "broker.access_token": access_ref.masked_value,
                "notifications.telegram.bot_token": bot_ref.masked_value,
                "notifications.telegram.chat_id": chat_ref.masked_value,
            }
            return updates, report

        if not getattr(cfg, "allow_plaintext_backward_compatibility", True):
            raise ValueError("Credential vault is disabled and plaintext backward compatibility is not allowed")
        updates = self.build_onboarding_updates(broker_norm, access_code, telegram_bot_token, telegram_chat_id)
        report["stored_in_local_vault"] = False
        report["warnings"].append("Vault mode is disabled; plaintext backward compatibility path is used.")
        report["masked_saved_credentials"] = {key: mask_secret(value) if _is_sensitive(key) else value for key, value in updates.items()}
        return updates, report

    def build_onboarding_updates(
        self,
        broker: str,
        access_code: str,
        telegram_bot_token: str,
        telegram_chat_id: str,
    ) -> dict[str, Any]:
        if str(broker or "").strip().lower() != "zerodha":
            raise ValueError("Phase 5 onboarding currently supports Zerodha as configured broker")
        updates = {
            "broker.name": "zerodha",
            "broker.access_token": str(access_code or "").strip(),
            "notifications.telegram.bot_token": str(telegram_bot_token or "").strip(),
            "notifications.telegram.chat_id": str(telegram_chat_id or "").strip(),
        }
        missing = [key for key, value in updates.items() if key != "broker.name" and not str(value).strip()]
        if missing:
            raise ValueError("Missing required config values: " + ", ".join(missing))
        return updates


    def build_static_onboarding_updates(
        self,
        *,
        broker: str = "Zerodha",
        kite_api_key: str = "",
        kite_api_secret: str = "",
        telegram_bot_token: str = "",
        telegram_chat_id: str = "",
        default_mode: str = "PAPER",
        selected_symbols: str = "NIFTY,BANKNIFTY",
    ) -> dict[str, Any]:
        """Build one-time/static registration config updates.

        Daily Kite access tokens are intentionally excluded from this method.
        Login remains responsible for daily access_code/access_token input.
        """
        broker_norm = str(broker or "Zerodha").strip().lower().replace(" kite", "")
        if broker_norm not in {"zerodha", "zerodha kite"}:
            raise ValueError("Dashboard registration currently supports Zerodha Kite only")
        symbols = [s.strip().upper() for s in str(selected_symbols or "NIFTY,BANKNIFTY").split(",") if s.strip()]
        if not symbols:
            symbols = ["NIFTY", "BANKNIFTY"]
        updates: dict[str, Any] = {
            "broker.name": "zerodha",
            "runtime_binding.default_mode": str(default_mode or "PAPER").upper(),
            "runtime_binding.selected_symbols": symbols,
        }
        if str(kite_api_key or "").strip():
            updates["broker.api_key"] = str(kite_api_key).strip()
        if str(kite_api_secret or "").strip():
            updates["broker.api_secret"] = str(kite_api_secret).strip()
        if str(telegram_bot_token or "").strip():
            updates["notifications.telegram.bot_token"] = str(telegram_bot_token).strip()
        if str(telegram_chat_id or "").strip():
            updates["notifications.telegram.chat_id"] = str(telegram_chat_id).strip()
        return updates

    def apply_updates(self, updates: dict[str, Any], actor: str, audit_log_path: str | Path | None = None) -> ConfigUpdateResult:
        if not updates:
            raise ValueError("No config updates provided")
        if not self.config_path.exists():
            raise FileNotFoundError(str(self.config_path))
        original_text = self.config_path.read_text(encoding="utf-8")
        data = yaml.safe_load(original_text) or {}
        if not isinstance(data, dict):
            raise ValueError("Config root must be a YAML mapping")
        for key, value in updates.items():
            _set_nested(data, key, value)
        ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        backup_path = self.config_path.with_suffix(self.config_path.suffix + f".{ts}.bak")
        temp_path = self.config_path.with_suffix(self.config_path.suffix + ".tmp")
        shutil.copy2(self.config_path, backup_path)
        temp_path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")
        reparsed = yaml.safe_load(temp_path.read_text(encoding="utf-8"))
        if not isinstance(reparsed, dict):
            temp_path.unlink(missing_ok=True)
            raise ValueError("Temporary config failed YAML validation")
        os.replace(temp_path, self.config_path)
        masked = {key: (mask_secret(value) if _is_sensitive(key) else value) for key, value in updates.items()}
        result = ConfigUpdateResult(
            status="UPDATED",
            config_path=str(self.config_path),
            backup_path=str(backup_path),
            temp_path=str(temp_path),
            actor=actor,
            masked_updates=masked,
        )
        if audit_log_path:
            audit_path = Path(audit_log_path)
            audit_path.parent.mkdir(parents=True, exist_ok=True)
            with audit_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"event": "CONFIG_UPDATED", **result.to_audit_dict()}, ensure_ascii=False) + "\n")
        return result
