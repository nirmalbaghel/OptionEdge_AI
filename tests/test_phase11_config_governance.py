from __future__ import annotations

import hashlib
from pathlib import Path

import yaml

from optionedge_ai.realtime_dashboard.auth.config_governance import (
    ApprovalStatus,
    ConfigApprovalWorkflow,
    ConfigChangeRequestStore,
    ConfigChangeValidator,
    ConfigGovernanceConfig,
    config_governance_payload,
    read_config_governance_audit,
)
from optionedge_ai.realtime_dashboard.page_registry import filter_pages_for_role, get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.config_governance_page import render_config_governance_page


def _workflow(tmp_path: Path, enabled: bool = True) -> tuple[ConfigApprovalWorkflow, Path]:
    cfg_path = tmp_path / "app_config.yaml"
    cfg_path.write_text(yaml.safe_dump({"broker": {"name": "zerodha"}, "symbols": {"enabled_symbols": ["NIFTY", "BANKNIFTY"]}}), encoding="utf-8")
    cfg = ConfigGovernanceConfig(
        enabled=enabled,
        audit_log_path=str(tmp_path / "config_governance.jsonl"),
        change_request_store_path=str(tmp_path / "requests.json"),
        backup_dir=str(tmp_path / "backups"),
        rollback_enabled=True,
    )
    return ConfigApprovalWorkflow(cfg, ConfigChangeRequestStore(cfg.change_request_store_path)), cfg_path


def test_config_governance_disabled_preserves_old_developer_flow(tmp_path: Path):
    workflow, _ = _workflow(tmp_path, enabled=False)
    payload = config_governance_payload(workflow, role="DEVELOPER_SUPPORT", username="dev")
    assert payload["config_governance_enabled"] is False
    assert payload["developer_flow_preserved"] is True


def test_protected_path_requires_admin_approval_and_non_admin_pending_request(tmp_path: Path):
    workflow, cfg_path = _workflow(tmp_path)
    req = workflow.create_change_request(
        actor_user_id="u1",
        actor_username="trader",
        actor_role="TRADER",
        config_path=str(cfg_path),
        updates={"broker.access_token_ref": "vault://broker.zerodha.access_token"},
    )
    assert req.requires_approval is True
    assert req.approval_status == ApprovalStatus.PENDING.value
    assert req.risk_level in {"HIGH", "MEDIUM", "CRITICAL"}


def test_viewer_cannot_request_protected_change(tmp_path: Path):
    workflow, cfg_path = _workflow(tmp_path)
    req = workflow.create_change_request(
        actor_user_id="v1",
        actor_username="viewer",
        actor_role="VIEWER",
        config_path=str(cfg_path),
        updates={"risk.max_daily_loss": 1000},
    )
    assert req.validation_status == "INVALID"
    assert any("VIEWER" in e for e in req.validation_errors)


def test_admin_can_approve_reject_and_apply_with_backup_and_rollback_ref(tmp_path: Path):
    workflow, cfg_path = _workflow(tmp_path)
    req = workflow.create_change_request(
        actor_user_id="u1",
        actor_username="trader",
        actor_role="TRADER",
        config_path=str(cfg_path),
        updates={"runtime_binding.default_mode": "PAPER"},
    )
    approved = workflow.approve(req.request_id, "admin")
    assert approved.approval_status == ApprovalStatus.APPROVED.value
    applied = workflow.apply(req.request_id, "admin")
    assert applied.approval_status == ApprovalStatus.APPLIED.value
    assert applied.backup_path
    assert applied.rollback_reference
    assert Path(applied.backup_path).exists()

    req2 = workflow.create_change_request(
        actor_user_id="u2",
        actor_username="dev",
        actor_role="DEVELOPER_SUPPORT",
        config_path=str(cfg_path),
        updates={"dashboard_auth.enabled": False},
    )
    rejected = workflow.reject(req2.request_id, "admin", "Not allowed today")
    assert rejected.approval_status == ApprovalStatus.REJECTED.value
    assert rejected.rejection_reason == "Not allowed today"


def test_masked_diff_never_exposes_full_tokens_or_chat_id(tmp_path: Path):
    workflow, cfg_path = _workflow(tmp_path)
    full_token = "1234567890abcdefTOKEN"
    req = workflow.create_change_request(
        actor_user_id="u1",
        actor_username="admin",
        actor_role="ADMIN",
        config_path=str(cfg_path),
        updates={"notifications.telegram.bot_token": full_token, "notifications.telegram.chat_id": "123456789"},
    )
    text = str(req.to_dict(include_updates=True)) + Path(workflow.config.change_request_store_path).read_text(encoding="utf-8")
    assert full_token not in text
    assert "123456789" not in str(req.masked_new_values)


def test_placeholder_default_secrets_rejected_and_symbol_scope_preserved():
    validator = ConfigChangeValidator(ConfigGovernanceConfig())
    result = validator.validate({"broker.access_token": "placeholder"}, requester_role="ADMIN")
    assert not result.valid
    assert any("Placeholder" in e for e in result.errors)
    bad_symbols = validator.validate({"market_data.enabled_symbols": ["NIFTY", "RELIANCE"]}, requester_role="ADMIN")
    assert not bad_symbols.valid
    assert any("NIFTY/BANKNIFTY" in e for e in bad_symbols.errors)


def test_live_mode_config_change_is_critical_risk():
    validator = ConfigChangeValidator(ConfigGovernanceConfig())
    result = validator.validate({"runtime_binding.default_mode": "LIVE"}, requester_role="ADMIN")
    assert result.risk_level == "CRITICAL"


def test_config_governance_page_registered_and_renders():
    page = get_page_definition("configgovernance")
    assert page is not None
    assert page.nav_group == "Admin & Settings"
    html = render_dashboard_page("configgovernance", {"current_role": "ADMIN"})
    assert "Config Governance & Approval" in html
    assert "configGovernancePendingRequests" in html
    assert "No broker/Kite/Telegram/order API" in html


def test_role_filtering_for_config_governance_page():
    admin_pages = [p.page_id for p in filter_pages_for_role("ADMIN", session_available=True)]
    trader_pages = [p.page_id for p in filter_pages_for_role("TRADER", session_available=True)]
    viewer_pages = [p.page_id for p in filter_pages_for_role("VIEWER", session_available=True)]
    assert "configgovernance" in admin_pages
    assert "configgovernance" in trader_pages
    assert "configgovernance" not in viewer_pages


def test_governance_audit_masks_values(tmp_path: Path):
    workflow, cfg_path = _workflow(tmp_path)
    req = workflow.create_change_request(
        actor_user_id="u1",
        actor_username="admin",
        actor_role="ADMIN",
        config_path=str(cfg_path),
        updates={"broker.access_token": "abcdefghijklmnop"},
    )
    rows = read_config_governance_audit(workflow.config.audit_log_path)
    assert rows
    assert "abcdefghijklmnop" not in str(rows)


def test_launch_json_preserved_hash():
    launch = Path(".vscode/launch.json")
    if launch.exists():
        assert hashlib.sha256(launch.read_bytes()).hexdigest() == "3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120"


def test_renderer_static_safety_text():
    html = render_config_governance_page({"current_role": "ADMIN"})
    assert "No broker/Kite/Telegram/order API calls" in html
    assert "No decision recomputation" in html or "No decision recomputation from this page" in html
