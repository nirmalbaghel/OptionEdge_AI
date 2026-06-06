from __future__ import annotations

import json
from pathlib import Path

import yaml

from optionedge_ai.realtime_dashboard.auth import (
    BrokerCredentialValidator,
    CredentialVaultConfig,
    LocalSecretsVault,
    SafeYamlConfigUpdater,
    TelegramCredentialValidator,
    credential_audit_rows,
    credential_vault_config_from_settings,
    render_login_page,
)
from optionedge_ai.realtime_dashboard.auth.credential_vault import SecretType
from optionedge_ai.realtime_dashboard.auth.user_rights_page import render_user_rights_page


class _Settings:
    def __init__(self, data):
        self.data = data

    def get(self, key, default=None):
        return self.data.get(key, default)


def test_vault_stores_secret_without_plaintext_and_retrieves(tmp_path: Path):
    vault_path = tmp_path / "vault.json"
    audit_path = tmp_path / "vault_audit.jsonl"
    secret = "kite-access-token-ABCDEF1234567890"
    vault = LocalSecretsVault(vault_path, audit_path)

    ref = vault.store_secret("broker.zerodha.access_token", secret, SecretType.BROKER_ACCESS_TOKEN.value, created_by="admin")

    assert ref.ref == "vault://broker.zerodha.access_token"
    assert vault.retrieve_secret("broker.zerodha.access_token") == secret
    raw = vault_path.read_text(encoding="utf-8")
    assert secret not in raw
    assert "ABCDEF1234567890" not in raw
    meta = vault.list_secret_metadata()[0]
    assert "protected_value" not in meta
    assert meta["masked_value"].startswith("kite")
    assert meta["fingerprint"]


def test_vault_rotate_and_delete_do_not_write_plaintext_to_audit(tmp_path: Path):
    vault_path = tmp_path / "vault.json"
    audit_path = tmp_path / "vault_audit.jsonl"
    old_secret = "telegram-old-token:abcdefghijklmnopqrstuvwxyz"
    new_secret = "telegram-new-token:abcdefghijklmnopqrstuvwxyz"
    vault = LocalSecretsVault(vault_path, audit_path)
    vault.store_secret("notifications.telegram.bot_token", old_secret, SecretType.TELEGRAM_BOT_TOKEN.value, created_by="admin")
    vault.rotate_secret("notifications.telegram.bot_token", new_secret, actor="admin")
    assert vault.retrieve_secret("notifications.telegram.bot_token") == new_secret
    vault.delete_secret("notifications.telegram.bot_token", actor="admin")
    assert vault.retrieve_secret("notifications.telegram.bot_token") is None
    audit = audit_path.read_text(encoding="utf-8")
    assert old_secret not in audit
    assert new_secret not in audit
    assert "CREDENTIAL_ROTATED" in audit
    assert "CREDENTIAL_DELETED" in audit


def test_broker_credential_validator_accepts_and_rejects_safely():
    validator = BrokerCredentialValidator()
    good = validator.validate_zerodha(broker="Zerodha", access_token="valid-access-token-123456789")
    bad = validator.validate_zerodha(broker="Zerodha", access_token="YOUR_ACCESS_TOKEN")
    empty = validator.validate_zerodha(broker="Other", access_token="")
    assert good.valid is True
    assert good.masked_value != "valid-access-token-123456789"
    assert bad.valid is False
    assert empty.valid is False
    assert "YOUR_ACCESS_TOKEN" not in str(bad.to_dict())


def test_telegram_validator_accepts_and_rejects_safely():
    validator = TelegramCredentialValidator()
    good = validator.validate(bot_token="123456789:abcdefghijklmnopqrstuvwxyzABCDEF", chat_id="-1001234567890")
    bad = validator.validate(bot_token="telegram_bot_token", chat_id="chat_id")
    assert good["bot_token"].valid is True
    assert good["chat_id"].valid is True
    assert bad["bot_token"].valid is False
    assert bad["chat_id"].valid is False
    assert "abcdefghijklmnopqrstuvwxyzABCDEF" not in str(good["bot_token"].to_dict())


def test_safe_config_updater_writes_vault_references_when_enabled(tmp_path: Path):
    config_path = tmp_path / "app_config.yaml"
    config_path.write_text("broker:\n  name: zerodha\nnotifications:\n  telegram: {}\n", encoding="utf-8")
    vault_config = CredentialVaultConfig(
        enabled=True,
        path=str(tmp_path / "vault.json"),
        audit_log_path=str(tmp_path / "credential_audit.jsonl"),
        prefer_references=True,
    )
    vault = LocalSecretsVault(vault_config.path, vault_config.audit_log_path)
    updater = SafeYamlConfigUpdater(config_path)
    updates, report = updater.build_onboarding_updates_with_vault(
        broker="Zerodha",
        access_code="valid-access-token-ABCDEFGHIJ",
        telegram_bot_token="123456789:abcdefghijklmnopqrstuvwxyzABCDEF",
        telegram_chat_id="-1001234567890",
        actor="admin",
        vault_config=vault_config,
        vault=vault,
    )
    result = updater.apply_updates(updates, actor="admin", audit_log_path=tmp_path / "config_audit.jsonl")
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert data["broker"]["access_token_ref"] == "vault://broker.zerodha.access_token"
    assert "access_token" not in data["broker"]
    assert data["notifications"]["telegram"]["bot_token_ref"].startswith("vault://")
    assert report["stored_in_local_vault"] is True
    assert result.masked_updates["broker.access_token_ref"] != "vault://broker.zerodha.access_token"
    combined = (tmp_path / "config_audit.jsonl").read_text(encoding="utf-8") + (tmp_path / "credential_audit.jsonl").read_text(encoding="utf-8")
    assert "valid-access-token-ABCDEFGHIJ" not in combined
    assert "123456789:abcdefghijklmnopqrstuvwxyzABCDEF" not in combined
    assert "-1001234567890" not in combined


def test_safe_config_updater_preserves_plaintext_backward_compatibility_when_vault_disabled(tmp_path: Path):
    config_path = tmp_path / "app_config.yaml"
    config_path.write_text("broker:\n  name: zerodha\nnotifications:\n  telegram: {}\n", encoding="utf-8")
    updater = SafeYamlConfigUpdater(config_path)
    updates, report = updater.build_onboarding_updates_with_vault(
        broker="Zerodha",
        access_code="valid-access-token-ABCDEFGHIJ",
        telegram_bot_token="123456789:abcdefghijklmnopqrstuvwxyzABCDEF",
        telegram_chat_id="-1001234567890",
        actor="admin",
        vault_config=CredentialVaultConfig(enabled=False, allow_plaintext_backward_compatibility=True),
    )
    updater.apply_updates(updates, actor="admin", audit_log_path=tmp_path / "config_audit.jsonl")
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert data["broker"]["access_token"] == "valid-access-token-ABCDEFGHIJ"
    assert report["stored_in_local_vault"] is False
    audit = (tmp_path / "config_audit.jsonl").read_text(encoding="utf-8")
    assert "valid-access-token-ABCDEFGHIJ" not in audit
    assert "123456789:abcdefghijklmnopqrstuvwxyzABCDEF" not in audit


def test_credential_audit_viewer_never_exposes_full_values(tmp_path: Path):
    audit_path = tmp_path / "credential_audit.jsonl"
    audit_path.write_text(
        json.dumps(
            {
                "event": "CREDENTIAL_CREATED",
                "event_time": "2026-05-31T00:00:00Z",
                "actor": "admin",
                "credential_type": "TELEGRAM_BOT_TOKEN",
                "action": "CREATED",
                "masked_value": "1234...CDEF",
                "fingerprint": "abc123",
                "status": "OK",
                "config_reference_updated": True,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    rows = credential_audit_rows(audit_path)
    assert rows[0]["masked_value"] == "1234...CDEF"
    rendered = render_user_rights_page([], current_role="ADMIN", credential_audit_path=str(audit_path))
    assert "Credential Vault Audit Viewer" in rendered
    assert "1234...CDEF" in rendered
    assert "TELEGRAM_BOT_TOKEN" in rendered
    assert "123456789:abcdefghijklmnopqrstuvwxyzABCDEF" not in rendered


def test_login_page_shows_vault_status_without_exposing_secret():
    html = render_login_page(
        first_admin_bootstrap=True,
        credential_vault_enabled=True,
        masked_credential_preview={"broker.access_token": "vali...7890"},
    )
    assert "Stored in local vault" in html
    assert "No broker/Telegram API call is made from this page" in html
    assert "vali...7890" in html
    assert "valid-access-token-1234567890" not in html


def test_credential_vault_config_from_settings():
    cfg = credential_vault_config_from_settings(
        _Settings(
            {
                "credential_vault.enabled": True,
                "credential_vault.path": "data/auth/custom_vault.json",
                "credential_vault.prefer_references": True,
                "credential_vault.allow_plaintext_backward_compatibility": False,
                "credential_vault.mask_visible_prefix": 3,
                "credential_vault.mask_visible_suffix": 2,
            }
        )
    )
    assert cfg.enabled is True
    assert cfg.path.endswith("custom_vault.json")
    assert cfg.allow_plaintext_backward_compatibility is False
    assert cfg.mask_visible_prefix == 3
    assert cfg.mask_visible_suffix == 2
