from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, Mapping, Tuple

SCHEMA_VERSION = "11.28.65"
MANUAL_OVERRIDE_TRUTH_LAYER = "MANUAL_OVERRIDE_TRUTH"

OVERRIDE_CATEGORY_TOKENS: Tuple[str, ...] = (
    "manual_override",
    "manual_overrides",
    "mobile_confirmation",
    "human_confirmation",
    "user_confirmation",
    "approval",
    "governance",
    "kill_switch",
    "control",
    "manual_command",
    "mode_change",
)

OVERRIDE_FIELD_TOKENS: Tuple[str, ...] = (
    "manual_override",
    "override_action",
    "override_type",
    "override_reason",
    "manual_action",
    "manual_reason",
    "human_approval",
    "user_approval",
    "mobile_confirmation",
    "user_confirmation",
    "confirmed_by",
    "approved_by",
    "rejected_by",
    "kill_switch_action",
    "kill_switch_status",
    "mode_change",
    "before_state",
    "after_state",
)

APPROVAL_ACTIONS = {"APPROVE", "APPROVED", "CONFIRM", "CONFIRMED", "ALLOW", "RESUME", "ENABLE", "PAPER", "LIVE"}
REJECTION_ACTIONS = {"REJECT", "REJECTED", "DECLINE", "DECLINED", "BLOCK", "NO_TRADE", "PAUSE", "DISABLE", "KILL_SWITCH_ON", "KILL_SWITCH_TRIGGERED"}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(value: Any) -> str:
    if value in (None, "", "None", "null", "NULL", "—"):
        return ""
    return str(value).strip()


def _stable_json(value: Any) -> str:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), default=str)
    except Exception:
        return json.dumps(str(value), sort_keys=True)


def _sha(value: Any, length: int = 18) -> str:
    return hashlib.sha256(_stable_json(value).encode("utf-8", errors="ignore")).hexdigest()[:length].upper()


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", "—"):
            return value
    return default


def _flatten(data: Mapping[str, Any], prefix: str = "") -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for key, value in data.items():
        dotted = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            out.update(_flatten(value, dotted))
        else:
            out[dotted] = value
    return out


def _truth_id(category: str, record: Mapping[str, Any]) -> str:
    raw = "|".join(
        _norm(record.get(k))
        for k in (
            "truth_id",
            "decision_id",
            "signal_id",
            "trade_id",
            "order_id",
            "broker_order_id",
            "position_id",
            "alert_id",
            "snapshot_id",
            "instrument",
            "mode",
            "manual_override_id",
        )
    )
    if not raw.replace("|", ""):
        raw = f"{category}|{_now()}"
    return "UTH-" + hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()


@dataclass(frozen=True)
class ManualOverrideTruthResult:
    schema_version: str
    timestamp: str
    truth_id: str
    correlation_id: str
    source_category: str
    instrument: str
    manual_override_status: str
    manual_override_action: str
    manual_override_score: float
    manual_override_reason: str
    manual_override_id: str
    override_detected: bool
    override_type: str
    override_action: str
    override_actor: str
    override_channel: str
    override_time: str
    override_reason: str
    affected_trade_id: str
    affected_decision_id: str
    affected_order_id: str
    affected_broker_order_id: str
    affected_position_id: str
    before_state: str
    after_state: str
    approval_state: str
    mobile_confirmation_state: str
    kill_switch_state: str
    mode_before: str
    mode_after: str
    manual_override_contract: str = "Manual approve/reject, mobile confirmation, kill-switch toggle and PAPER/LIVE mode changes must preserve who/what triggered it, time, reason, affected trade/order/position, and before/after state under the same truth_id."
    hard_gate_contract: str = "A manual override cannot bypass data-truth, broker-truth, risk, protection, kill-switch or unified hard-enforcement gates. Missing actor/reason/state for an active override blocks execution."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True
    truth_layer: str = MANUAL_OVERRIDE_TRUTH_LAYER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedManualOverrideTruthAuthority:
    """Central manual override truth for human/mobile/governance controls.

    Manual controls are safety-critical data.  They must not remain isolated in
    a dashboard button, mobile confirmation response, kill-switch file or mode
    toggle.  This authority records the operator/action/time/reason/before-after
    state while explicitly preserving the rule that overrides never bypass
    normal risk, data-truth, broker-truth, protection and kill-switch gates.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.enabled = bool(self._get("unified_truth.manual_override.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.manual_override.fail_closed", True))
        self.require_reason = bool(self._get("unified_truth.manual_override.require_reason", True))
        self.require_actor = bool(self._get("unified_truth.manual_override.require_actor", True))

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        if not self.enabled:
            r.setdefault("manual_override_status", "DISABLED")
            r.setdefault("manual_override_action", "ALLOW")
            return r
        if str(category).startswith("unified_manual_override") or str(category).startswith("unified_published_manual_override"):
            return r
        result = self.evaluate_record(category, r)
        r["manual_override_status"] = result.manual_override_status
        r["manual_override_action"] = result.manual_override_action
        r["manual_override_score"] = result.manual_override_score
        r["manual_override_reason"] = result.manual_override_reason
        r["manual_override_id"] = result.manual_override_id
        r["manual_override_detected"] = result.override_detected
        r["override_type"] = result.override_type
        r["override_actor"] = result.override_actor
        r["override_channel"] = result.override_channel
        r["override_time"] = result.override_time
        r["override_reason"] = result.override_reason
        r["manual_override_truth_layer"] = MANUAL_OVERRIDE_TRUTH_LAYER
        r["manual_override_contract_version"] = SCHEMA_VERSION
        return r

    def evaluate_record(self, category: str, record: Mapping[str, Any]) -> ManualOverrideTruthResult:
        flat = _flatten(record) if isinstance(record, Mapping) else {}
        category_l = str(category).lower()
        override_detected = any(token in category_l for token in OVERRIDE_CATEGORY_TOKENS) or any(
            token in str(key).lower() for key in flat for token in OVERRIDE_FIELD_TOKENS
        )
        action = _norm(_first(
            record.get("override_action"), record.get("manual_action"), record.get("action"),
            record.get("decision_action"), record.get("approval_action"), record.get("command"),
            record.get("kill_switch_action"), record.get("mode_change"), default=""
        )).upper()
        actor = _norm(_first(
            record.get("override_actor"), record.get("actor"), record.get("user"), record.get("username"),
            record.get("approved_by"), record.get("rejected_by"), record.get("confirmed_by"),
            record.get("operator"), record.get("source"), default=""
        ))
        channel = _norm(_first(record.get("override_channel"), record.get("channel"), record.get("source_channel"), record.get("source"), default="SYSTEM"))
        reason = _norm(_first(record.get("override_reason"), record.get("manual_reason"), record.get("reason"), record.get("comment"), record.get("note"), default=""))
        before = _norm(_first(record.get("before_state"), record.get("previous_state"), record.get("old_state"), record.get("from_state"), default=""))
        after = _norm(_first(record.get("after_state"), record.get("new_state"), record.get("to_state"), record.get("status"), default=""))
        override_time = _norm(_first(record.get("override_time"), record.get("timestamp"), record.get("logged_at"), record.get("time"), default=_now()))
        override_type = self._override_type(category_l, record, action)
        if not override_detected:
            status = "MANUAL_OVERRIDE_NOT_APPLICABLE"
            gate_action = "ALLOW"
            score = 100.0
            msg = "No manual approval/rejection/mobile confirmation/kill-switch/mode override was present on this row."
        else:
            missing = []
            if self.require_actor and not actor:
                missing.append("override_actor")
            if self.require_reason and action not in {"", "STATUS", "OBSERVE"} and not reason:
                missing.append("override_reason")
            if override_type in {"KILL_SWITCH", "MODE_CHANGE"} and not (before or after):
                missing.append("before_after_state")
            if missing:
                status = "MANUAL_OVERRIDE_EVIDENCE_MISSING"
                gate_action = "NO_TRADE" if self.fail_closed else "WAIT"
                score = 45.0
                msg = "Manual override/control event is missing required evidence: " + ", ".join(missing)
            else:
                status = "MANUAL_OVERRIDE_RECORDED"
                gate_action = "ALLOW_IF_OTHER_GATES_PASS"
                score = 100.0
                msg = "Manual override/control evidence is preserved and remains subordinate to unified hard-enforcement gates."
        manual_id = _norm(record.get("manual_override_id")) or "MOR-" + _sha({"category": category, "actor": actor, "action": action, "time": override_time, "trade": record.get("trade_id")}, 18)
        approval_state = "APPROVED" if action in APPROVAL_ACTIONS else ("REJECTED_OR_BLOCKED" if action in REJECTION_ACTIONS else ("RECORDED" if override_detected else "NOT_APPLICABLE"))
        mobile_state = _norm(_first(record.get("mobile_confirmation_state"), record.get("mobile_confirmation"), record.get("user_confirmation"), record.get("human_confirmation"), default="NOT_APPLICABLE"))
        kill_state = _norm(_first(record.get("kill_switch_state"), record.get("kill_switch_status"), record.get("kill_switch_active"), default="NOT_APPLICABLE"))
        mode_before = _norm(_first(record.get("mode_before"), record.get("previous_mode"), record.get("from_mode"), default=""))
        mode_after = _norm(_first(record.get("mode_after"), record.get("new_mode"), record.get("to_mode"), record.get("mode"), default=""))
        truth_id = _norm(record.get("truth_id")) or _truth_id(category, {**record, "manual_override_id": manual_id})
        correlation_id = _norm(record.get("correlation_id")) or "CORR-" + _sha({"truth_id": truth_id, "manual_override_id": manual_id}, 16)
        return ManualOverrideTruthResult(
            schema_version=SCHEMA_VERSION,
            timestamp=override_time,
            truth_id=truth_id,
            correlation_id=correlation_id,
            source_category=str(category),
            instrument=_norm(_first(record.get("instrument"), record.get("symbol"))),
            manual_override_status=status,
            manual_override_action=gate_action,
            manual_override_score=score,
            manual_override_reason=msg,
            manual_override_id=manual_id,
            override_detected=override_detected,
            override_type=override_type,
            override_action=action,
            override_actor=actor,
            override_channel=channel,
            override_time=override_time,
            override_reason=reason,
            affected_trade_id=_norm(_first(record.get("trade_id"), record.get("affected_trade_id"))),
            affected_decision_id=_norm(_first(record.get("decision_id"), record.get("affected_decision_id"))),
            affected_order_id=_norm(_first(record.get("order_id"), record.get("affected_order_id"))),
            affected_broker_order_id=_norm(_first(record.get("broker_order_id"), record.get("affected_broker_order_id"))),
            affected_position_id=_norm(_first(record.get("position_id"), record.get("affected_position_id"))),
            before_state=before,
            after_state=after,
            approval_state=approval_state,
            mobile_confirmation_state=mobile_state,
            kill_switch_state=kill_state,
            mode_before=mode_before,
            mode_after=mode_after,
        )

    def build_manual_override_layer(self, base: Mapping[str, Any], decision: Any = None, override_record: Any = None) -> Dict[str, Any]:
        record: Dict[str, Any] = dict(base)
        if override_record is not None:
            record.update(_flatten(override_record) if isinstance(override_record, Mapping) else {"override_record": str(override_record)})
        result = self.evaluate_record("unified_truth_hub_layer", record)
        return {
            **dict(base),
            "layer": MANUAL_OVERRIDE_TRUTH_LAYER,
            "truth_layer": MANUAL_OVERRIDE_TRUTH_LAYER,
            "status": result.manual_override_status,
            "score": result.manual_override_score,
            "action": result.manual_override_action,
            "reason": result.manual_override_reason,
            "reasons": result.manual_override_reason,
            "diagnostics.manual_override_id": result.manual_override_id,
            "diagnostics.override_detected": result.override_detected,
            "diagnostics.override_type": result.override_type,
            "diagnostics.override_action": result.override_action,
            "diagnostics.override_actor": result.override_actor,
            "diagnostics.override_channel": result.override_channel,
            "diagnostics.override_time": result.override_time,
            "diagnostics.override_reason": result.override_reason,
            "diagnostics.affected_trade_id": result.affected_trade_id,
            "diagnostics.affected_decision_id": result.affected_decision_id,
            "diagnostics.affected_order_id": result.affected_order_id,
            "diagnostics.before_state": result.before_state,
            "diagnostics.after_state": result.after_state,
            "manual_override_status": result.manual_override_status,
            "manual_override_action": result.manual_override_action,
            "manual_override_score": result.manual_override_score,
            "manual_override_reason": result.manual_override_reason,
            "manual_override_id": result.manual_override_id,
            "manual_override_contract": result.manual_override_contract,
            "hard_gate_contract": result.hard_gate_contract,
            "fake_dummy_data": False,
            "dynamic_data_only": True,
        }

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> Iterable[Tuple[str, Dict[str, Any]]]:
        if str(category).startswith("unified_manual_override") or str(category).startswith("unified_published_manual_override"):
            return []
        result = self.evaluate_record(category, record)
        row = result.to_dict()
        if result.override_detected or result.manual_override_status == "MANUAL_OVERRIDE_EVIDENCE_MISSING":
            mirrors = [("unified_manual_override_truth", row), ("unified_manual_override_status", row)]
            if result.manual_override_status == "MANUAL_OVERRIDE_EVIDENCE_MISSING":
                mirrors.append(("unified_manual_override_violations", row))
            return mirrors
        # Keep no-override rows centralized only when the original row is already a unified truth/gate row.
        if str(category).startswith("unified_"):
            return [("unified_manual_override_status", row)]
        return []

    def _override_type(self, category_l: str, record: Mapping[str, Any], action: str) -> str:
        text = " ".join([category_l, action.lower(), " ".join(str(k).lower() for k in record.keys())])
        if "kill_switch" in text or "kill switch" in text:
            return "KILL_SWITCH"
        if "mobile" in text or "confirmation" in text:
            return "MOBILE_CONFIRMATION"
        if "mode" in text and ("paper" in text or "live" in text or "mode_change" in text):
            return "MODE_CHANGE"
        if "approve" in text or "reject" in text or "manual" in text or "override" in text:
            return "MANUAL_APPROVAL_REJECTION"
        return "NONE"

    def _get(self, dotted: str, default: Any = None) -> Any:
        if self.settings is not None and hasattr(self.settings, "get"):
            try:
                return self.settings.get(dotted, default)
            except Exception:
                return default
        return default
