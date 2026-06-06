"""Auth-gated configuration governance and approval workflow.

Phase 11 is dashboard-safe: it validates and stages config changes without
calling broker/Kite/Telegram, placing orders, or recomputing decisions.
"""
from __future__ import annotations

import json
import os
import shutil
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

import yaml

from .rbac import DashboardRole, normalize_role
from .safe_config_writer import SafeYamlConfigUpdater, mask_secret

SENSITIVE_PARTS = ("token", "secret", "password", "api_key", "chat_id", "access_code", "access_token")
ALLOWED_SYMBOLS = {"NIFTY", "BANKNIFTY"}
DEFAULT_PROTECTED_PATHS = (
    "broker.*", "notifications.telegram.*", "dashboard_auth.*", "runtime_binding.*",
    "credential_vault.*", "risk.*", "execution.*", "live_trading.*", "capital.*",
    "strategy_selection.*", "market_data.*", "kill_switch.*", "order_management.*",
)


class ConfigChangeType(str, Enum):
    CREATE = "CREATE"
    UPDATE = "UPDATE"
    DELETE = "DELETE"
    ROTATE_SECRET = "ROTATE_SECRET"
    ROLLBACK = "ROLLBACK"


class ApprovalStatus(str, Enum):
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    APPLIED = "APPLIED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"


class ConfigRiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


def _utc() -> str:
    return datetime.now(timezone.utc).isoformat()


def _is_sensitive_key(key: str) -> bool:
    low = str(key).lower()
    return any(p in low for p in SENSITIVE_PARTS)


def mask_config_value(key: str, value: Any) -> Any:
    if isinstance(value, dict):
        return {k: mask_config_value(f"{key}.{k}", v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_config_value(key, v) for v in value]
    return mask_secret(value) if _is_sensitive_key(key) else value


def _path_matches(pattern: str, key: str) -> bool:
    pattern = str(pattern or "").strip().lower()
    key = str(key or "").strip().lower()
    if pattern.endswith(".*"):
        return key == pattern[:-2] or key.startswith(pattern[:-1])
    return key == pattern or key.startswith(pattern + ".")


def _get_nested(data: dict[str, Any], dotted_key: str) -> Any:
    cur: Any = data
    for part in [p for p in dotted_key.split(".") if p]:
        if not isinstance(cur, dict) or part not in cur:
            return None
        cur = cur[part]
    return cur


@dataclass
class ConfigGovernanceConfig:
    enabled: bool = False
    require_admin_approval: bool = True
    protected_paths: list[str] = field(default_factory=lambda: list(DEFAULT_PROTECTED_PATHS))
    allow_developer_bypass_when_disabled: bool = True
    audit_log_path: str = "data/logs/config_governance.jsonl"
    change_request_store_path: str = "data/auth/config_change_requests.json"
    backup_dir: str = "data/auth/config_backups"
    rollback_enabled: bool = True
    mask_sensitive_values: bool = True
    max_pending_requests: int = 100


def config_governance_config_from_settings(settings: Any) -> ConfigGovernanceConfig:
    def get(key: str, default: Any) -> Any:
        try:
            return settings.get(key, default)
        except Exception:
            return default
    protected = get("config_governance.protected_paths", list(DEFAULT_PROTECTED_PATHS))
    if isinstance(protected, str):
        protected = [p.strip() for p in protected.split(",") if p.strip()]
    return ConfigGovernanceConfig(
        enabled=bool(get("config_governance.enabled", False)),
        require_admin_approval=bool(get("config_governance.require_admin_approval", True)),
        protected_paths=list(protected or DEFAULT_PROTECTED_PATHS),
        allow_developer_bypass_when_disabled=bool(get("config_governance.allow_developer_bypass_when_disabled", True)),
        audit_log_path=str(get("config_governance.audit_log_path", "data/logs/config_governance.jsonl")),
        change_request_store_path=str(get("config_governance.change_request_store_path", "data/auth/config_change_requests.json")),
        backup_dir=str(get("config_governance.backup_dir", "data/auth/config_backups")),
        rollback_enabled=bool(get("config_governance.rollback_enabled", True)),
        mask_sensitive_values=bool(get("config_governance.mask_sensitive_values", True)),
        max_pending_requests=int(get("config_governance.max_pending_requests", 100)),
    )


@dataclass
class ConfigChangeRequest:
    request_id: str
    requested_by_user_id: str
    requested_by_username: str
    requested_by_role: str
    requested_at: str
    config_path: str
    change_type: str
    target_keys: list[str]
    masked_old_values: dict[str, Any]
    masked_new_values: dict[str, Any]
    requires_approval: bool
    approval_status: str = ApprovalStatus.PENDING.value
    approved_by: str = ""
    approved_at: str = ""
    rejection_reason: str = ""
    validation_status: str = "NOT_VALIDATED"
    validation_errors: list[str] = field(default_factory=list)
    backup_path: str = ""
    applied_at: str = ""
    rollback_reference: str = ""
    risk_level: str = ConfigRiskLevel.LOW.value
    # raw updates are kept local for apply but sanitized via safe serializer below
    updates: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, *, include_updates: bool = True) -> dict[str, Any]:
        data = asdict(self)
        if include_updates:
            data["updates"] = {k: mask_config_value(k, v) for k, v in self.updates.items()}
        else:
            data.pop("updates", None)
        return data

    def storage_dict(self) -> dict[str, Any]:
        data = asdict(self)
        # Keep non-secret raw values for apply; mask secret-bearing values even at rest in request store.
        data["updates"] = {k: (mask_secret(v) if _is_sensitive_key(k) else v) for k, v in self.updates.items()}
        return data


class ConfigChangeRequestStore:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    def _load(self) -> list[ConfigChangeRequest]:
        if not self.path.exists():
            return []
        raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
        return [ConfigChangeRequest(**row) for row in raw]

    def _save(self, rows: list[ConfigChangeRequest]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps([r.storage_dict() for r in rows], indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    def create_request(self, request: ConfigChangeRequest) -> ConfigChangeRequest:
        rows = self._load()
        rows.append(request)
        self._save(rows)
        return request

    def list_pending(self) -> list[ConfigChangeRequest]:
        return [r for r in self._load() if r.approval_status == ApprovalStatus.PENDING.value]

    def list_by_user(self, username: str) -> list[ConfigChangeRequest]:
        return [r for r in self._load() if r.requested_by_username == username]

    def list_all(self) -> list[ConfigChangeRequest]:
        return self._load()

    def get_request(self, request_id: str) -> ConfigChangeRequest | None:
        return next((r for r in self._load() if r.request_id == request_id), None)

    def _update(self, request_id: str, mutate) -> ConfigChangeRequest | None:
        rows = self._load(); changed = None
        for idx, row in enumerate(rows):
            if row.request_id == request_id:
                mutate(row); rows[idx] = row; changed = row; break
        if changed: self._save(rows)
        return changed

    def approve_request(self, request_id: str, approved_by: str) -> ConfigChangeRequest | None:
        return self._update(request_id, lambda r: (setattr(r, "approval_status", ApprovalStatus.APPROVED.value), setattr(r, "approved_by", approved_by), setattr(r, "approved_at", _utc())))

    def reject_request(self, request_id: str, approved_by: str, reason: str) -> ConfigChangeRequest | None:
        return self._update(request_id, lambda r: (setattr(r, "approval_status", ApprovalStatus.REJECTED.value), setattr(r, "approved_by", approved_by), setattr(r, "approved_at", _utc()), setattr(r, "rejection_reason", reason)))

    def mark_applied(self, request_id: str, backup_path: str, rollback_reference: str = "") -> ConfigChangeRequest | None:
        return self._update(request_id, lambda r: (setattr(r, "approval_status", ApprovalStatus.APPLIED.value), setattr(r, "backup_path", backup_path), setattr(r, "applied_at", _utc()), setattr(r, "rollback_reference", rollback_reference or backup_path)))

    def mark_failed(self, request_id: str, errors: list[str]) -> ConfigChangeRequest | None:
        return self._update(request_id, lambda r: (setattr(r, "approval_status", ApprovalStatus.FAILED.value), setattr(r, "validation_errors", errors)))

    def cancel_request(self, request_id: str) -> ConfigChangeRequest | None:
        return self._update(request_id, lambda r: setattr(r, "approval_status", ApprovalStatus.CANCELLED.value))


@dataclass
class ConfigValidationResult:
    validation_status: str
    errors: list[str]
    risk_level: str
    requires_approval: bool
    protected_keys: list[str]

    @property
    def valid(self) -> bool:
        return self.validation_status == "VALID"


class ConfigChangeValidator:
    def __init__(self, governance_config: ConfigGovernanceConfig | None = None):
        self.config = governance_config or ConfigGovernanceConfig()

    def is_protected_key(self, key: str) -> bool:
        return any(_path_matches(pattern, key) for pattern in self.config.protected_paths)

    def risk_for_keys(self, updates: dict[str, Any]) -> str:
        keys = list(updates.keys())
        if any(k.startswith("live_trading") or ("mode" in k.lower() and str(updates[k]).upper() == "LIVE") for k in keys):
            return ConfigRiskLevel.CRITICAL.value
        if any(k.startswith(("broker", "notifications.telegram", "credential_vault", "execution", "order_management", "kill_switch")) for k in keys):
            return ConfigRiskLevel.HIGH.value
        if any(k.startswith(("risk", "capital", "runtime_binding", "dashboard_auth", "strategy_selection", "market_data")) for k in keys):
            return ConfigRiskLevel.MEDIUM.value
        return ConfigRiskLevel.LOW.value

    def validate(self, updates: dict[str, Any], *, requester_role: str = "VIEWER") -> ConfigValidationResult:
        errors: list[str] = []
        if not isinstance(updates, dict) or not updates:
            errors.append("No config updates supplied")
        try:
            yaml.safe_load(yaml.safe_dump(updates, sort_keys=False))
        except Exception as exc:
            errors.append("YAML parse safety failed: " + str(exc))
        for key, value in (updates or {}).items():
            text = str(value or "")
            if _is_sensitive_key(key):
                if not text or text.lower() in {"your_token", "your_access_token", "your_api_key", "placeholder", "changeme", "dummy", "test"}:
                    errors.append(f"Placeholder/default secret rejected for {key}")
            if key.endswith("selected_symbols") or key.endswith("enabled_symbols"):
                values = value if isinstance(value, list) else [v.strip() for v in str(value).split(",")]
                bad = [str(v).upper() for v in values if str(v).upper() not in ALLOWED_SYMBOLS]
                if bad:
                    errors.append("Only NIFTY/BANKNIFTY symbols are allowed: " + ", ".join(bad))
            if key.endswith("_ref") and text and not text.startswith("vault://"):
                errors.append(f"Credential reference must start with vault:// for {key}")
        protected = [k for k in (updates or {}) if self.is_protected_key(k)]
        role = normalize_role(requester_role)
        requires = bool(self.config.require_admin_approval and protected and role != DashboardRole.ADMIN)
        return ConfigValidationResult("INVALID" if errors else "VALID", errors, self.risk_for_keys(updates or {}), requires, protected)


def write_config_governance_audit(path: str | Path, event: str, payload: dict[str, Any]) -> None:
    audit_path = Path(path)
    audit_path.parent.mkdir(parents=True, exist_ok=True)
    safe_payload = {k: mask_config_value(k, v) for k, v in payload.items()}
    with audit_path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"event": event, "event_time": _utc(), **safe_payload}, ensure_ascii=False) + "\n")


class ConfigApprovalWorkflow:
    def __init__(self, governance_config: ConfigGovernanceConfig, store: ConfigChangeRequestStore):
        self.config = governance_config
        self.store = store
        self.validator = ConfigChangeValidator(governance_config)

    def developer_compatibility_context(self) -> dict[str, Any]:
        return {
            "config_governance_enabled": self.config.enabled,
            "developer_flow_preserved": (not self.config.enabled and self.config.allow_developer_bypass_when_disabled),
        }

    def create_change_request(self, *, actor_user_id: str, actor_username: str, actor_role: str, config_path: str, updates: dict[str, Any], change_type: str = "UPDATE") -> ConfigChangeRequest:
        validation = self.validator.validate(updates, requester_role=actor_role)
        old_values: dict[str, Any] = {}
        try:
            raw = yaml.safe_load(Path(config_path).read_text(encoding="utf-8")) if Path(config_path).exists() else {}
            if not isinstance(raw, dict): raw = {}
            old_values = {k: mask_config_value(k, _get_nested(raw, k)) for k in updates.keys()}
        except Exception:
            old_values = {}
        role = normalize_role(actor_role)
        if role == DashboardRole.VIEWER and validation.protected_keys:
            validation.errors.append("VIEWER cannot request protected config change")
            validation.validation_status = "INVALID"
        req = ConfigChangeRequest(
            request_id="cfg_" + uuid.uuid4().hex[:16],
            requested_by_user_id=actor_user_id,
            requested_by_username=actor_username,
            requested_by_role=role.value,
            requested_at=_utc(),
            config_path=str(config_path),
            change_type=str(change_type).upper(),
            target_keys=list(updates.keys()),
            masked_old_values=old_values,
            masked_new_values={k: mask_config_value(k, v) for k, v in updates.items()},
            requires_approval=validation.requires_approval,
            validation_status=validation.validation_status,
            validation_errors=validation.errors,
            risk_level=validation.risk_level,
            updates=updates,
        )
        self.store.create_request(req)
        write_config_governance_audit(self.config.audit_log_path, "CONFIG_CHANGE_REQUESTED", req.to_dict(include_updates=True))
        write_config_governance_audit(self.config.audit_log_path, "CONFIG_CHANGE_VALIDATED", {"request_id": req.request_id, "validation_status": req.validation_status, "errors": req.validation_errors})
        return req

    def approve(self, request_id: str, admin_username: str) -> ConfigChangeRequest:
        req = self.store.get_request(request_id)
        if not req: raise ValueError("Config change request not found")
        changed = self.store.approve_request(request_id, admin_username)
        write_config_governance_audit(self.config.audit_log_path, "CONFIG_CHANGE_APPROVED", {"request_id": request_id, "approved_by": admin_username})
        return changed or req

    def reject(self, request_id: str, admin_username: str, reason: str) -> ConfigChangeRequest:
        req = self.store.reject_request(request_id, admin_username, reason)
        if not req: raise ValueError("Config change request not found")
        write_config_governance_audit(self.config.audit_log_path, "CONFIG_CHANGE_REJECTED", {"request_id": request_id, "approved_by": admin_username, "reason": reason})
        return req

    def apply(self, request_id: str, admin_username: str) -> ConfigChangeRequest:
        req = self.store.get_request(request_id)
        if not req: raise ValueError("Config change request not found")
        if req.approval_status not in {ApprovalStatus.APPROVED.value, ApprovalStatus.PENDING.value}:
            raise ValueError("Only pending/approved requests can be applied")
        if req.requires_approval and req.approval_status != ApprovalStatus.APPROVED.value:
            raise PermissionError("Protected config change requires ADMIN approval before apply")
        Path(self.config.backup_dir).mkdir(parents=True, exist_ok=True)
        if Path(req.config_path).exists():
            governance_backup = Path(self.config.backup_dir) / (Path(req.config_path).name + f".{req.request_id}.bak")
            shutil.copy2(req.config_path, governance_backup)
        else:
            governance_backup = Path(self.config.backup_dir) / (f"missing.{req.request_id}.bak")
            governance_backup.write_text("", encoding="utf-8")
        try:
            result = SafeYamlConfigUpdater(req.config_path).apply_updates(req.updates, actor=admin_username, audit_log_path=self.config.audit_log_path)
            changed = self.store.mark_applied(request_id, result.backup_path or str(governance_backup), rollback_reference=str(governance_backup))
            write_config_governance_audit(self.config.audit_log_path, "CONFIG_CHANGE_APPLIED", {"request_id": request_id, "backup_path": result.backup_path, "rollback_reference": str(governance_backup), "masked_updates": result.masked_updates})
            return changed or req
        except Exception as exc:
            self.store.mark_failed(request_id, [str(exc)])
            write_config_governance_audit(self.config.audit_log_path, "CONFIG_CHANGE_FAILED", {"request_id": request_id, "error": str(exc)})
            raise

    def rollback(self, request_id: str, admin_username: str) -> dict[str, Any]:
        if not self.config.rollback_enabled:
            raise PermissionError("Rollback is disabled")
        req = self.store.get_request(request_id)
        if not req or not req.rollback_reference:
            raise ValueError("No rollback reference available")
        write_config_governance_audit(self.config.audit_log_path, "CONFIG_ROLLBACK_REQUESTED", {"request_id": request_id, "actor": admin_username})
        shutil.copy2(req.rollback_reference, req.config_path)
        write_config_governance_audit(self.config.audit_log_path, "CONFIG_ROLLBACK_APPLIED", {"request_id": request_id, "actor": admin_username, "rollback_reference": req.rollback_reference})
        return {"status": "ROLLED_BACK", "request_id": request_id, "rollback_reference": req.rollback_reference}


def config_governance_payload(workflow: ConfigApprovalWorkflow, *, role: str = "VIEWER", username: str = "", session_available: bool = False) -> dict[str, Any]:
    normalized = normalize_role(role)
    requests = workflow.store.list_all()
    rows = [r.to_dict(include_updates=False) for r in requests][-100:]
    can_request = normalized in {DashboardRole.ADMIN, DashboardRole.TRADER, DashboardRole.DEVELOPER_SUPPORT}
    can_approve = normalized == DashboardRole.ADMIN
    return {
        "status": "OK",
        "config_governance_enabled": workflow.config.enabled,
        "developer_flow_preserved": (not workflow.config.enabled and workflow.config.allow_developer_bypass_when_disabled),
        "role": normalized.value,
        "username": username,
        "session_available": session_available,
        "can_request": can_request,
        "can_approve": can_approve,
        "can_apply": can_approve,
        "can_rollback": can_approve and workflow.config.rollback_enabled,
        "pending_requests": [r.to_dict(include_updates=False) for r in workflow.store.list_pending()],
        "request_history": rows,
        "audit_rows": read_config_governance_audit(workflow.config.audit_log_path),
        "safety_contract": {
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute": False,
            "masked_values_only": True,
        },
    }


def read_config_governance_audit(path: str | Path, limit: int = 100) -> list[dict[str, Any]]:
    p = Path(path)
    if not p.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in p.read_text(encoding="utf-8").splitlines()[-limit:]:
        try:
            raw = json.loads(line)
            rows.append({k: mask_config_value(k, v) for k, v in raw.items()})
        except Exception:
            continue
    return rows
