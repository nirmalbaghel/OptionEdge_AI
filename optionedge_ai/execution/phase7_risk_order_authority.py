from __future__ import annotations

import hashlib
import json
import os
import time
import uuid
from dataclasses import asdict, dataclass, field, replace
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, MutableMapping, Sequence

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.contracts.models import ExecutionPlan


PHASE7_REASON_CODES = frozenset(
    {
        "RISK_GATEWAY_APPROVED",
        "RISK_GATEWAY_REJECTED",
        "RISK_POLICY_VERSION_MISSING",
        "RISK_STATE_INVALID",
        "BROKER_TRUTH_MISSING",
        "BROKER_TRUTH_STALE",
        "BROKER_TRUTH_REPAIR_QUEUED",
        "BROKER_TRUTH_CIRCUIT_OPEN",
        "BROKER_POSITION_MISMATCH",
        "BROKER_ORDER_MISMATCH",
        "BROKER_MARGIN_UNKNOWN",
        "BROKER_TRUTH_RECONCILIATION_REQUIRED",
        "KILL_SWITCH_ACTIVE",
        "HUMAN_APPROVAL_REQUIRED",
        "HUMAN_REJECTED",
        "AUTO_APPROVAL_BLOCKED",
        "DUPLICATE_ORDER_INTENT_BLOCKED",
        "IDEMPOTENCY_KEY_ALREADY_USED",
        "IDEMPOTENCY_STATE_MISSING",
        "IDEMPOTENCY_STORE_UNAVAILABLE",
        "ORDER_INTENT_NOT_JOURNALED",
        "CRITICAL_JOURNAL_WRITE_FAILED",
        "INVALID_LIFECYCLE_TRANSITION",
        "ORDER_LIFECYCLE_STATE_MISSING",
        "ORDER_PREPARE_FAILED",
        "ORDER_SUBMIT_BLOCKED_BY_POLICY",
        "LIVE_ORDER_DISABLED",
        "LIVE_ORDER_DRY_RUN_ONLY",
        "PAPER_LIVE_PARITY_VIOLATION",
        "PROTECTION_PLAN_MISSING",
        "PROTECTION_NOT_VERIFIED",
        "PROTECTION_MISSING_BLOCK_NEW_TRADE",
        "SL_VERIFICATION_FAILED",
        "TARGET_VERIFICATION_FAILED",
        "POSITION_UNPROTECTED",
        "PROTECTION_REPAIR_QUEUED",
        "FILL_NOT_VERIFIED",
        "PARTIAL_FILL_PENDING",
        "FILL_QTY_MISMATCH",
        "POSITION_SYNC_REQUIRED",
        "BROKER_INTERNAL_POSITION_DIFF",
        "ORPHAN_ORDER_DETECTED",
        "ORPHAN_POSITION_DETECTED",
        "RECONCILIATION_REQUIRED",
        "DECISION_SNAPSHOT_EXPIRED",
        "ORDER_INTENT_EXPIRED",
        "ORDER_PARAMETERS_NOT_FROZEN",
        "ORDER_AUTHORITY_APPROVED",
        "ORDER_AUTHORITY_BLOCKED",
        "FILL_VERIFIED",
        "RECONCILIATION_REPAIR_QUEUE_FAILED",
    }
)

_SECRET_KEYS = ("api_key", "access_token", "token", "secret", "password", "authorization", "auth")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _enum_value(value: Any) -> str:
    return getattr(value, "value", str(value or ""))


def _redact(value: Any) -> Any:
    if isinstance(value, Mapping):
        out: dict[str, Any] = {}
        for k, v in value.items():
            key = str(k)
            if any(s in key.lower() for s in _SECRET_KEYS):
                out[key] = "<REDACTED>"
            else:
                out[key] = _redact(v)
        return out
    if isinstance(value, (list, tuple)):
        return [_redact(v) for v in value]
    if isinstance(value, str) and any(s in value.lower() for s in _SECRET_KEYS):
        return "<REDACTED>"
    return value


def _safe_json(value: Any) -> str:
    try:
        return json.dumps(_redact(value), sort_keys=True, default=str, separators=(",", ":"))
    except Exception:
        return str(_redact(value))


def _hash_payload(value: Any, length: int = 16) -> str:
    return hashlib.sha256(_safe_json(value).encode("utf-8")).hexdigest()[:length]


class Phase7OrderSafetyError(RuntimeError):
    pass


class OrderLifecycleState(str, Enum):
    INTENT_CREATED = "INTENT_CREATED"
    INTENT_JOURNALED = "INTENT_JOURNALED"
    RISK_APPROVED = "RISK_APPROVED"
    USER_APPROVED = "USER_APPROVED"
    AUTO_APPROVED = "AUTO_APPROVED"
    ORDER_PREPARED = "ORDER_PREPARED"
    ORDER_SUBMITTED = "ORDER_SUBMITTED"
    BROKER_ACCEPTED = "BROKER_ACCEPTED"
    BROKER_REJECTED = "BROKER_REJECTED"
    PARTIAL_FILL = "PARTIAL_FILL"
    FILLED = "FILLED"
    PROTECTION_PENDING = "PROTECTION_PENDING"
    PROTECTION_VERIFIED = "PROTECTION_VERIFIED"
    PROTECTION_MISSING = "PROTECTION_MISSING"
    EXIT_REQUESTED = "EXIT_REQUESTED"
    EXIT_SUBMITTED = "EXIT_SUBMITTED"
    EXIT_FILLED = "EXIT_FILLED"
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    ORPHAN_ORDER_DETECTED = "ORPHAN_ORDER_DETECTED"
    ORPHAN_POSITION_DETECTED = "ORPHAN_POSITION_DETECTED"
    CLOSED = "CLOSED"
    FAILED_SAFE_BLOCKED = "FAILED_SAFE_BLOCKED"


_ALLOWED_TRANSITIONS: dict[OrderLifecycleState, frozenset[OrderLifecycleState]] = {
    OrderLifecycleState.INTENT_CREATED: frozenset({OrderLifecycleState.INTENT_JOURNALED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.INTENT_JOURNALED: frozenset({OrderLifecycleState.RISK_APPROVED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.RISK_APPROVED: frozenset({OrderLifecycleState.USER_APPROVED, OrderLifecycleState.AUTO_APPROVED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.USER_APPROVED: frozenset({OrderLifecycleState.ORDER_PREPARED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.AUTO_APPROVED: frozenset({OrderLifecycleState.ORDER_PREPARED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.ORDER_PREPARED: frozenset({OrderLifecycleState.ORDER_SUBMITTED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.ORDER_SUBMITTED: frozenset({OrderLifecycleState.BROKER_ACCEPTED, OrderLifecycleState.BROKER_REJECTED, OrderLifecycleState.PARTIAL_FILL, OrderLifecycleState.FILLED, OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.BROKER_ACCEPTED: frozenset({OrderLifecycleState.PARTIAL_FILL, OrderLifecycleState.FILLED, OrderLifecycleState.CANCEL_REQUESTED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.BROKER_REJECTED: frozenset({OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.CLOSED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.PARTIAL_FILL: frozenset({OrderLifecycleState.FILLED, OrderLifecycleState.PROTECTION_PENDING, OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.FILLED: frozenset({OrderLifecycleState.PROTECTION_PENDING, OrderLifecycleState.PROTECTION_VERIFIED, OrderLifecycleState.PROTECTION_MISSING, OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.PROTECTION_PENDING: frozenset({OrderLifecycleState.PROTECTION_VERIFIED, OrderLifecycleState.PROTECTION_MISSING, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.PROTECTION_VERIFIED: frozenset({OrderLifecycleState.EXIT_REQUESTED, OrderLifecycleState.CANCEL_REQUESTED, OrderLifecycleState.CLOSED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.PROTECTION_MISSING: frozenset({OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.EXIT_REQUESTED: frozenset({OrderLifecycleState.EXIT_SUBMITTED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.EXIT_SUBMITTED: frozenset({OrderLifecycleState.EXIT_FILLED, OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.EXIT_FILLED: frozenset({OrderLifecycleState.CLOSED, OrderLifecycleState.RECONCILIATION_REQUIRED}),
    OrderLifecycleState.CANCEL_REQUESTED: frozenset({OrderLifecycleState.CANCELLED, OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.CANCELLED: frozenset({OrderLifecycleState.CLOSED, OrderLifecycleState.RECONCILIATION_REQUIRED}),
    OrderLifecycleState.RECONCILIATION_REQUIRED: frozenset({OrderLifecycleState.CLOSED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.ORPHAN_ORDER_DETECTED: frozenset({OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.ORPHAN_POSITION_DETECTED: frozenset({OrderLifecycleState.RECONCILIATION_REQUIRED, OrderLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderLifecycleState.CLOSED: frozenset(),
    OrderLifecycleState.FAILED_SAFE_BLOCKED: frozenset(),
}


@dataclass(frozen=True)
class LifecycleTransition:
    from_state: str
    to_state: str
    reason_code: str
    timestamp: str = field(default_factory=_utc_now)
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "evidence": _redact(dict(self.evidence or {}))}


class OrderLifecycleManager:
    def __init__(self, *, intent_id: str = "", decision_id: str = "", runtime_mode: str = "PAPER") -> None:
        self.intent_id = intent_id or f"OI-{uuid.uuid4().hex[:16]}"
        self.decision_id = str(decision_id or "NO_DECISION")
        self.runtime_mode = str(runtime_mode or "PAPER").upper()
        self.state = OrderLifecycleState.INTENT_CREATED
        self.transitions: list[LifecycleTransition] = [
            LifecycleTransition("START", self.state.value, "ORDER_INTENT_CREATED", evidence={"decision_id": self.decision_id, "runtime_mode": self.runtime_mode})
        ]

    def transition(self, target: OrderLifecycleState | str, reason_code: str, evidence: Mapping[str, Any] | None = None) -> None:
        target_state = target if isinstance(target, OrderLifecycleState) else OrderLifecycleState(str(target))
        allowed = _ALLOWED_TRANSITIONS.get(self.state, frozenset())
        if target_state not in allowed:
            raise Phase7OrderSafetyError(f"INVALID_LIFECYCLE_TRANSITION:{self.state.value}_TO_{target_state.value}")
        previous = self.state
        self.state = target_state
        self.transitions.append(LifecycleTransition(previous.value, target_state.value, reason_code or "ORDER_LIFECYCLE_TRANSITION", evidence=dict(evidence or {})))

    def fail_safe(self, reason_code: str, evidence: Mapping[str, Any] | None = None) -> None:
        if self.state not in {OrderLifecycleState.CLOSED, OrderLifecycleState.FAILED_SAFE_BLOCKED}:
            self.transition(OrderLifecycleState.FAILED_SAFE_BLOCKED, reason_code or "ORDER_SUBMIT_BLOCKED_BY_POLICY", evidence or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "decision_id": self.decision_id,
            "runtime_mode": self.runtime_mode,
            "state": self.state.value,
            "allowed_next_states": [x.value for x in _ALLOWED_TRANSITIONS.get(self.state, frozenset())],
            "transition_log": [x.to_dict() for x in self.transitions],
            "schema_version": "phase7_order_lifecycle.v1",
        }


@dataclass(frozen=True)
class BrokerTruthSnapshot:
    symbol: str
    runtime_mode: str
    version: str
    source: str
    created_monotonic: float = field(default_factory=time.monotonic)
    freshness_budget_ms: float = 5000.0
    positions: Mapping[str, Any] = field(default_factory=dict)
    open_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    submitted_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    accepted_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    rejected_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    filled_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    partial_fills: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    cancelled_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    pending_protection_orders: tuple[Mapping[str, Any], ...] = field(default_factory=tuple)
    protection_verified: bool = False
    margin_ready: bool | None = True
    repair_queued: bool = False
    circuit_open: bool = False
    reconciliation_required: bool = False
    position_mismatch: bool = False
    order_mismatch: bool = False
    orphan_order_detected: bool = False
    orphan_position_detected: bool = False
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    schema_version: str = "broker_truth_store.v1"

    def age_ms(self) -> float:
        return round(max(0.0, (time.monotonic() - float(self.created_monotonic or 0.0)) * 1000.0), 3)

    @property
    def fresh(self) -> bool:
        return self.age_ms() <= float(self.freshness_budget_ms or 0.0)

    @property
    def approved(self) -> bool:
        return (
            self.fresh
            and not self.repair_queued
            and not self.circuit_open
            and not self.reconciliation_required
            and not self.position_mismatch
            and not self.order_mismatch
            and not self.orphan_order_detected
            and not self.orphan_position_detected
            and self.margin_ready is True
        )

    def reason_list(self) -> list[str]:
        problem_prefixes = (
            "BROKER_TRUTH_MISSING", "BROKER_TRUTH_STALE", "BROKER_TRUTH_REPAIR_QUEUED",
            "BROKER_TRUTH_CIRCUIT_OPEN", "BROKER_POSITION_MISMATCH", "BROKER_ORDER_MISMATCH",
            "BROKER_MARGIN_UNKNOWN", "BROKER_TRUTH_RECONCILIATION_REQUIRED",
            "ORPHAN_ORDER_DETECTED", "ORPHAN_POSITION_DETECTED", "RECONCILIATION_REQUIRED",
        )
        reasons = [r for r in self.reason_codes if str(r).upper().startswith(problem_prefixes)]
        if not self.fresh:
            reasons.append("BROKER_TRUTH_STALE")
        if self.repair_queued:
            reasons.append("BROKER_TRUTH_REPAIR_QUEUED")
        if self.circuit_open:
            reasons.append("BROKER_TRUTH_CIRCUIT_OPEN")
        if self.position_mismatch:
            reasons.append("BROKER_POSITION_MISMATCH")
        if self.order_mismatch:
            reasons.append("BROKER_ORDER_MISMATCH")
        if self.margin_ready is None:
            reasons.append("BROKER_MARGIN_UNKNOWN")
        if self.reconciliation_required:
            reasons.append("BROKER_TRUTH_RECONCILIATION_REQUIRED")
        if self.orphan_order_detected:
            reasons.append("ORPHAN_ORDER_DETECTED")
        if self.orphan_position_detected:
            reasons.append("ORPHAN_POSITION_DETECTED")
        return list(dict.fromkeys(reasons))

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["age_ms"] = self.age_ms()
        data["fresh"] = self.fresh
        data["approved"] = self.approved
        data["reason_codes"] = self.reason_list()
        return _redact(data)


class BrokerTruthStore:
    def __init__(self, *, freshness_budget_ms: float = 5000.0) -> None:
        self.freshness_budget_ms = max(1.0, float(freshness_budget_ms or 5000.0))
        self._truth: dict[tuple[str, str], BrokerTruthSnapshot] = {}
        self._approved_writer_paths = {"broker_truth_ingestion", "order_lifecycle", "api_repair_scheduler_p0", "paper_truth_source"}
        self._publish_count = 0

    def register_writer_path(self, writer_path: str) -> None:
        if writer_path:
            self._approved_writer_paths.add(str(writer_path))

    def publish(
        self,
        *,
        symbol: str,
        runtime_mode: str,
        source: str,
        writer_path: str,
        version: str = "",
        **kwargs: Any,
    ) -> BrokerTruthSnapshot:
        writer = str(writer_path or "")
        if writer not in self._approved_writer_paths:
            raise Phase7OrderSafetyError(f"BROKER_TRUTH_WRITE_PATH_REJECTED:{writer or 'MISSING'}")
        snap = BrokerTruthSnapshot(
            symbol=str(symbol or "UNKNOWN").upper(),
            runtime_mode=str(runtime_mode or "PAPER").upper(),
            version=version or f"BT-{uuid.uuid4().hex[:12]}",
            source=str(source or writer),
            freshness_budget_ms=self.freshness_budget_ms,
            **kwargs,
        )
        self._truth[(snap.symbol, snap.runtime_mode)] = snap
        self._publish_count += 1
        return snap

    def ensure_paper_truth(self, symbol: str, runtime_mode: str) -> BrokerTruthSnapshot:
        mode = str(runtime_mode or "PAPER").upper()
        existing = self.read(symbol, mode)
        if existing is not None:
            return existing
        if mode in {"PAPER", "RESEARCH", "SHADOW"}:
            return self.publish(
                symbol=symbol,
                runtime_mode=mode,
                source="PAPER_TRUTH_SOURCE_EXPLICIT",
                writer_path="paper_truth_source",
                positions={},
                reason_codes=("PAPER_BROKER_TRUTH_READY",),
            )
        raise Phase7OrderSafetyError("BROKER_TRUTH_MISSING")

    def read(self, symbol: str, runtime_mode: str) -> BrokerTruthSnapshot | None:
        return self._truth.get((str(symbol or "UNKNOWN").upper(), str(runtime_mode or "PAPER").upper()))

    def metrics(self) -> dict[str, Any]:
        stale = 0
        mismatch = 0
        for snap in self._truth.values():
            stale += 0 if snap.fresh else 1
            mismatch += 1 if (snap.position_mismatch or snap.order_mismatch) else 0
        return {
            "schema_version": "broker_truth_store_metrics.v1",
            "publish_count": self._publish_count,
            "snapshot_count": len(self._truth),
            "broker_truth_stale_count": stale,
            "broker_truth_mismatch_count": mismatch,
            "approved_writer_paths": sorted(self._approved_writer_paths),
        }


class IdempotencyGuard:
    def __init__(self, *, retention_seconds: float = 900.0) -> None:
        self.retention_seconds = max(1.0, float(retention_seconds or 900.0))
        self._reserved: dict[str, float] = {}
        self.reserve_count = 0
        self.duplicate_count = 0

    def build_key(self, *, plan: ExecutionPlan, snapshot_id: str, risk_policy_version: str, broker_truth_version: str) -> str:
        legs = []
        for leg in getattr(plan, "legs", []) or []:
            legs.append(
                {
                    "exchange": getattr(leg, "exchange", ""),
                    "tradingsymbol": getattr(leg, "tradingsymbol", ""),
                    "instrument_token": getattr(leg, "instrument_token", ""),
                    "side": _enum_value(getattr(leg, "transaction", "")),
                    "qty": getattr(leg, "quantity", 0),
                    "expiry": getattr(leg, "expiry", ""),
                    "strike": getattr(leg, "strike", ""),
                    "option_type": _enum_value(getattr(leg, "option_type", "")),
                }
            )
        raw = {
            "runtime_mode": _enum_value(getattr(plan, "mode", "PAPER")),
            "symbol": getattr(plan, "instrument", ""),
            "strategy": getattr(plan, "strategy_name", ""),
            "snapshot_id": snapshot_id,
            "decision_id": getattr(plan, "decision_id", ""),
            "legs": legs,
            "order_type": _enum_value(getattr(plan, "order_type", "")),
            "risk_policy_version": risk_policy_version,
            "broker_truth_version": broker_truth_version,
            "price_fingerprint": _hash_payload({"entry": getattr(plan, "entry", None), "rr": getattr(plan, "risk_reward", None)}, 12),
        }
        return "IDEMP-" + _hash_payload(raw, 24)

    def reserve(self, key: str) -> tuple[bool, str]:
        now = time.monotonic()
        expired = [k for k, ts in self._reserved.items() if now - ts > self.retention_seconds]
        for k in expired:
            self._reserved.pop(k, None)
        if not key:
            return False, "IDEMPOTENCY_STATE_MISSING"
        if key in self._reserved:
            self.duplicate_count += 1
            return False, "IDEMPOTENCY_KEY_ALREADY_USED"
        self._reserved[key] = now
        self.reserve_count += 1
        return True, "IDEMPOTENCY_KEY_RESERVED"

    def release(self, key: str, *, reason: str = "") -> bool:
        if key and key in self._reserved:
            self._reserved.pop(key, None)
            return True
        return False

    def metrics(self) -> dict[str, Any]:
        return {
            "idempotency_key_reserved_count": self.reserve_count,
            "duplicate_intent_blocked_count": self.duplicate_count,
            "reserved_keys": len(self._reserved),
            "schema_version": "idempotency_guard_metrics.v1",
        }


@dataclass(frozen=True)
class KillSwitchPolicy:
    state: str
    reason: str = ""
    human_state: str = "AUTO_APPROVAL_ALLOWED"
    auto_approval_allowed: bool = True

    @property
    def approved(self) -> bool:
        return self.state == "KILL_SWITCH_CLEAR" and self.human_state in {"HUMAN_APPROVED", "AUTO_APPROVAL_ALLOWED"} and self.auto_approval_allowed


class KillSwitchHumanOverridePolicy:
    def __init__(self, *, kill_switch_active: bool = False, human_approval_required: bool = False, human_approved: bool = False, auto_approval_allowed: bool = True) -> None:
        self.kill_switch_active = bool(kill_switch_active)
        self.human_approval_required = bool(human_approval_required)
        self.human_approved = bool(human_approved)
        self.auto_approval_allowed = bool(auto_approval_allowed)

    def evaluate(self) -> KillSwitchPolicy:
        if self.kill_switch_active:
            return KillSwitchPolicy("KILL_SWITCH_ACTIVE", "KILL_SWITCH_ACTIVE", "AUTO_APPROVAL_BLOCKED", False)
        if self.human_approval_required and not self.human_approved:
            return KillSwitchPolicy("KILL_SWITCH_CLEAR", "HUMAN_APPROVAL_REQUIRED", "HUMAN_APPROVAL_REQUIRED", False)
        if self.human_approval_required and self.human_approved:
            return KillSwitchPolicy("KILL_SWITCH_CLEAR", "HUMAN_APPROVED", "HUMAN_APPROVED", True)
        if not self.auto_approval_allowed:
            return KillSwitchPolicy("KILL_SWITCH_CLEAR", "AUTO_APPROVAL_BLOCKED", "AUTO_APPROVAL_BLOCKED", False)
        return KillSwitchPolicy("KILL_SWITCH_CLEAR", "AUTO_APPROVAL_ALLOWED", "AUTO_APPROVAL_ALLOWED", True)


class CriticalJournal:
    def __init__(self, path: str = "data/logs/critical_order_journal.jsonl", *, fail_writes: bool = False) -> None:
        self.path = Path(path or "data/logs/critical_order_journal.jsonl")
        self.fail_writes = bool(fail_writes)
        self.write_count = 0
        self.failure_count = 0
        self.last_error = ""

    def append(self, event: Mapping[str, Any]) -> tuple[bool, str, str]:
        if self.fail_writes:
            self.failure_count += 1
            self.last_error = "CRITICAL_JOURNAL_WRITE_FAILED:INJECTED"
            return False, "", "CRITICAL_JOURNAL_WRITE_FAILED"
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            journal_id = str(event.get("journal_id") or f"JRN-{uuid.uuid4().hex[:16]}")
            row = {"journal_id": journal_id, "timestamp": _utc_now(), **_redact(dict(event))}
            with self.path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(row, sort_keys=True, default=str) + "\n")
            self.write_count += 1
            return True, journal_id, "INTENT_JOURNALED"
        except Exception as exc:
            self.failure_count += 1
            self.last_error = "CRITICAL_JOURNAL_WRITE_FAILED:" + str(exc).split("\n", 1)[0][:180]
            return False, "", "CRITICAL_JOURNAL_WRITE_FAILED"

    def metrics(self) -> dict[str, Any]:
        return {
            "critical_journal_write_count": self.write_count,
            "critical_journal_failure_count": self.failure_count,
            "critical_journal_path": str(self.path),
            "critical_journal_last_error": _redact(self.last_error),
        }


class ProtectionVerifier:
    def __init__(self, *, require_protection: bool = True) -> None:
        self.require_protection = bool(require_protection)

    def evaluate(self, plan: ExecutionPlan) -> tuple[bool, list[str], dict[str, Any]]:
        if not self.require_protection:
            return True, ["PROTECTION_NOT_REQUIRED"], {"protection_required": False}
        entry = getattr(plan, "entry", None)
        stop_loss = getattr(entry, "stop_loss", None)
        target = getattr(entry, "target", None)
        reasons: list[str] = []
        if stop_loss is None:
            reasons.append("PROTECTION_PLAN_MISSING")
            reasons.append("SL_VERIFICATION_FAILED")
        if target is None:
            reasons.append("PROTECTION_PLAN_MISSING")
            reasons.append("TARGET_VERIFICATION_FAILED")
        if reasons:
            reasons.append("PROTECTION_MISSING_BLOCK_NEW_TRADE")
            return False, list(dict.fromkeys(reasons)), {"stop_loss": stop_loss, "target": target, "protection_required": True}
        return True, ["PROTECTION_VERIFIED"], {"stop_loss": stop_loss, "target": target, "protection_required": True, "protection_plan_id": "PROT-" + _hash_payload({"sl": stop_loss, "target": target}, 12)}


class FillReconciliationEngine:
    def verify(self, *, expected_qty: int, filled_qty: int, average_price: float | None = None, broker_order_id: str = "", paper_order_id: str = "") -> tuple[bool, list[str], dict[str, Any]]:
        if filled_qty <= 0:
            return False, ["FILL_NOT_VERIFIED"], {"expected_qty": expected_qty, "filled_qty": filled_qty}
        if filled_qty != expected_qty:
            return False, ["PARTIAL_FILL_PENDING", "FILL_QTY_MISMATCH"], {"expected_qty": expected_qty, "filled_qty": filled_qty}
        return True, ["FILL_VERIFIED"], {"expected_qty": expected_qty, "filled_qty": filled_qty, "average_price": average_price, "broker_order_id": broker_order_id, "paper_order_id": paper_order_id}


@dataclass(frozen=True)
class RiskGatewayDecision:
    approved: bool
    reason_codes: tuple[str, ...]
    diagnostics: Mapping[str, Any]
    risk_gateway_ms: float
    risk_policy_version: str

    def to_dict(self) -> dict[str, Any]:
        return {**asdict(self), "diagnostics": _redact(dict(self.diagnostics or {}))}


class RiskGateway:
    def __init__(self, settings: Mapping[str, Any] | None = None) -> None:
        settings = settings or {}
        self.max_loss = float(settings.get("phase7_risk.max_loss", settings.get("risk.max_loss", 25000.0)) or 25000.0)
        self.daily_loss = float(settings.get("phase7_risk.daily_loss", settings.get("risk.daily_loss", 50000.0)) or 50000.0)
        self.order_intent_ttl_ms = float(settings.get("phase7_risk.order_intent_ttl_ms", 1000.0) or 1000.0)
        self.policy_version = str(settings.get("phase7_risk.policy_version", "phase7_risk_policy.v1") or "phase7_risk_policy.v1")

    def evaluate(
        self,
        *,
        plan: ExecutionPlan,
        broker_truth: BrokerTruthSnapshot,
        protection_ok: bool,
        kill_policy: KillSwitchPolicy,
        snapshot_id: str,
        snapshot_valid_until_mono_ns: int | None = None,
    ) -> RiskGatewayDecision:
        start = time.perf_counter()
        reasons: list[str] = []
        diagnostics: dict[str, Any] = {
            "decision_id": getattr(plan, "decision_id", ""),
            "snapshot_id": snapshot_id,
            "symbol": getattr(plan, "instrument", ""),
            "runtime_mode": _enum_value(getattr(plan, "mode", "PAPER")),
            "broker_truth_version": broker_truth.version if broker_truth else "",
            "risk_policy_version": self.policy_version,
        }
        if not self.policy_version:
            reasons.append("RISK_POLICY_VERSION_MISSING")
        if not getattr(plan, "decision_id", ""):
            reasons.append("RISK_STATE_INVALID")
        if not snapshot_id:
            reasons.append("RISK_STATE_INVALID")
        if snapshot_valid_until_mono_ns is not None and time.monotonic_ns() > int(snapshot_valid_until_mono_ns):
            reasons.append("DECISION_SNAPSHOT_EXPIRED")
        if not broker_truth:
            reasons.append("BROKER_TRUTH_MISSING")
        else:
            reasons.extend(broker_truth.reason_list())
            if not broker_truth.approved:
                if not broker_truth.reason_list():
                    reasons.append("BROKER_TRUTH_STALE")
        if not kill_policy.approved:
            if kill_policy.state == "KILL_SWITCH_ACTIVE":
                reasons.append("KILL_SWITCH_ACTIVE")
            if kill_policy.human_state == "HUMAN_APPROVAL_REQUIRED":
                reasons.append("HUMAN_APPROVAL_REQUIRED")
            if kill_policy.human_state == "AUTO_APPROVAL_BLOCKED":
                reasons.append("AUTO_APPROVAL_BLOCKED")
        if not protection_ok:
            reasons.append("PROTECTION_PLAN_MISSING")
        qty = sum(abs(int(getattr(leg, "quantity", 0) or 0)) for leg in getattr(plan, "legs", []) or [])
        if qty <= 0:
            reasons.append("RISK_STATE_INVALID")
        rr = getattr(getattr(plan, "risk_reward", None), "rr_ratio", None)
        diagnostics["rr_ratio"] = rr
        diagnostics["total_leg_quantity"] = qty
        approved = not reasons
        if approved:
            reasons.append("RISK_GATEWAY_APPROVED")
        else:
            reasons.insert(0, "RISK_GATEWAY_REJECTED")
        return RiskGatewayDecision(approved, tuple(dict.fromkeys(reasons)), diagnostics, round((time.perf_counter() - start) * 1000.0, 3), self.policy_version)


@dataclass(frozen=True)
class Phase7ExecutionAuthorityResult:
    approved: bool
    reason_codes: tuple[str, ...]
    runtime_mode: str
    decision_id: str
    snapshot_id: str
    intent_id: str
    idempotency_key: str
    journal_id: str
    lifecycle_state: str
    lifecycle: Mapping[str, Any]
    risk_decision: Mapping[str, Any]
    broker_truth: Mapping[str, Any]
    protection: Mapping[str, Any]
    metrics: Mapping[str, Any]
    diagnostics: Mapping[str, Any]
    adapter_boundary_reached: bool = False
    paper_live_parity_status: str = "NOT_EVALUATED"
    live_order_call_allowed: bool = False
    paper_order_call_allowed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return _redact(asdict(self))


class Phase7ExecutionGateway:
    """Single common order authority for PAPER and LIVE before final adapter.

    The final PAPER/LIVE adapter is deliberately outside this class. Everything
    before that boundary is shared: broker truth, risk, idempotency, kill switch,
    lifecycle, critical journal and protection contract.
    """

    def __init__(self, settings: Mapping[str, Any] | None = None, *, broker_truth_store: BrokerTruthStore | None = None, idempotency_guard: IdempotencyGuard | None = None, journal: CriticalJournal | None = None, api_repair_scheduler: Any | None = None) -> None:
        self.settings: Mapping[str, Any] = settings or {}
        self.broker_truth_store = broker_truth_store or BrokerTruthStore(freshness_budget_ms=float(self.settings.get("phase7.broker_truth_freshness_budget_ms", 5000.0) or 5000.0))
        self.idempotency_guard = idempotency_guard or IdempotencyGuard(retention_seconds=float(self.settings.get("phase7.idempotency_retention_seconds", 900.0) or 900.0))
        self.kill_policy_engine = KillSwitchHumanOverridePolicy(
            kill_switch_active=bool(self.settings.get("phase7.kill_switch_active", False)),
            human_approval_required=bool(self.settings.get("phase7.human_approval_required", False)),
            human_approved=bool(self.settings.get("phase7.human_approved", False)),
            auto_approval_allowed=bool(self.settings.get("phase7.auto_approval_allowed", True)),
        )
        self.risk_gateway = RiskGateway(self.settings)
        self.protection_verifier = ProtectionVerifier(require_protection=bool(self.settings.get("phase7.protection_required", True)))
        self.fill_reconciliation = FillReconciliationEngine()
        journal_path = str(self.settings.get("phase7.critical_journal_path", "data/logs/critical_order_journal.jsonl") or "data/logs/critical_order_journal.jsonl")
        self.journal = journal or CriticalJournal(journal_path, fail_writes=bool(self.settings.get("phase7.inject_journal_failure", False)))
        self.live_trading_enabled = bool(self.settings.get("phase7.live_trading_enabled", self.settings.get("execution.live_trading_enabled", False)))
        self.live_dry_run_only = bool(self.settings.get("phase7.live_dry_run_only", True))
        self.parity_check_enabled = bool(self.settings.get("phase7.paper_live_parity_check_enabled", True))
        self.api_repair_scheduler = api_repair_scheduler
        self.last_result: Phase7ExecutionAuthorityResult | None = None
        self._active_lifecycles: dict[str, OrderLifecycleManager] = {}
        self.last_reconciliation_error: str = ""
        self.metrics: MutableMapping[str, Any] = {
            "risk_approved_count": 0,
            "risk_rejected_count": 0,
            "risk_reject_reason_count": {},
            "broker_truth_stale_count": 0,
            "broker_truth_mismatch_count": 0,
            "idempotency_key_reserved_count": 0,
            "duplicate_intent_blocked_count": 0,
            "lifecycle_transition_count": 0,
            "invalid_lifecycle_transition_count": 0,
            "critical_journal_failure_count": 0,
            "paper_live_parity_check_count": 0,
            "protection_verified_count": 0,
            "protection_missing_count": 0,
            "fill_verified_count": 0,
            "fill_verification_failed_count": 0,
            "orphan_order_detected_count": 0,
            "orphan_position_detected_count": 0,
            "reconciliation_required_count": 0,
        }

    def authorize_plan(self, plan: ExecutionPlan, *, snapshot_envelope: Mapping[str, Any] | None = None) -> Phase7ExecutionAuthorityResult:
        start = time.perf_counter()
        mode = _enum_value(getattr(plan, "mode", TradingMode.PAPER)).upper()
        symbol = str(getattr(plan, "instrument", "UNKNOWN") or "UNKNOWN").upper()
        snapshot_envelope = dict(snapshot_envelope or {})
        snapshot_id = str(snapshot_envelope.get("snapshot_id") or f"SNAP-{getattr(plan, 'decision_id', '') or 'NO_DECISION'}")
        snapshot_valid_until_mono_ns = snapshot_envelope.get("valid_until_mono_ns")
        lifecycle = OrderLifecycleManager(decision_id=getattr(plan, "decision_id", ""), runtime_mode=mode)
        reasons: list[str] = []
        try:
            broker_truth = self.broker_truth_store.ensure_paper_truth(symbol, mode)
        except Phase7OrderSafetyError:
            broker_truth = self.broker_truth_store.read(symbol, mode)
        if broker_truth is None:
            broker_truth_dict = {"approved": False, "reason_codes": ["BROKER_TRUTH_MISSING"], "version": ""}
            broker_truth_version = ""
            reasons.append("BROKER_TRUTH_MISSING")
        else:
            broker_truth_dict = broker_truth.to_dict()
            broker_truth_version = broker_truth.version
        protection_ok, protection_reasons, protection_diag = self.protection_verifier.evaluate(plan)
        if protection_ok:
            self.metrics["protection_verified_count"] += 1
        else:
            self.metrics["protection_missing_count"] += 1
            reasons.extend(protection_reasons)
        kill_policy = self.kill_policy_engine.evaluate()
        risk_decision = self.risk_gateway.evaluate(
            plan=plan,
            broker_truth=broker_truth,
            protection_ok=protection_ok,
            kill_policy=kill_policy,
            snapshot_id=snapshot_id,
            snapshot_valid_until_mono_ns=int(snapshot_valid_until_mono_ns) if snapshot_valid_until_mono_ns is not None else None,
        )
        if risk_decision.approved:
            self.metrics["risk_approved_count"] += 1
        else:
            self.metrics["risk_rejected_count"] += 1
            counter = dict(self.metrics.get("risk_reject_reason_count", {}))
            for r in risk_decision.reason_codes:
                counter[r] = counter.get(r, 0) + 1
            self.metrics["risk_reject_reason_count"] = counter
            reasons.extend(risk_decision.reason_codes)
        idempotency_key = self.idempotency_guard.build_key(plan=plan, snapshot_id=snapshot_id, risk_policy_version=risk_decision.risk_policy_version, broker_truth_version=broker_truth_version)
        idempotency_ok = False
        idempotency_reason = "IDEMPOTENCY_STATE_MISSING"
        if risk_decision.approved:
            idempotency_ok, idempotency_reason = self.idempotency_guard.reserve(idempotency_key)
            if idempotency_ok:
                self.metrics["idempotency_key_reserved_count"] += 1
            else:
                self.metrics["duplicate_intent_blocked_count"] += 1
                reasons.append("DUPLICATE_ORDER_INTENT_BLOCKED")
                reasons.append(idempotency_reason)
        if not risk_decision.approved:
            try:
                lifecycle.fail_safe("RISK_GATEWAY_REJECTED", {"reasons": risk_decision.reason_codes})
            except Exception:
                self.metrics["invalid_lifecycle_transition_count"] += 1
            return self._result(
                approved=False,
                reasons=list(dict.fromkeys(reasons or list(risk_decision.reason_codes))),
                mode=mode,
                plan=plan,
                snapshot_id=snapshot_id,
                lifecycle=lifecycle,
                risk_decision=risk_decision,
                broker_truth_dict=broker_truth_dict,
                protection_diag=protection_diag,
                idempotency_key=idempotency_key,
                journal_id="",
                start_perf=start,
                diagnostics={"kill_switch": asdict(kill_policy), "idempotency_reason": idempotency_reason},
            )
        if not idempotency_ok:
            try:
                lifecycle.fail_safe("DUPLICATE_ORDER_INTENT_BLOCKED", {"idempotency_reason": idempotency_reason})
            except Exception:
                self.metrics["invalid_lifecycle_transition_count"] += 1
            return self._result(False, list(dict.fromkeys(reasons)), mode, plan, snapshot_id, lifecycle, risk_decision, broker_truth_dict, protection_diag, idempotency_key, "", start, {"idempotency_reason": idempotency_reason})
        journal_event = {
            "event_id": "EVT-" + uuid.uuid4().hex[:16],
            "runtime_mode": mode,
            "decision_id": getattr(plan, "decision_id", ""),
            "snapshot_id": snapshot_id,
            "symbol": symbol,
            "strategy": getattr(plan, "strategy_name", ""),
            "strategy_version": str(getattr(plan, "strategy_version", "") or "unknown"),
            "state_vector_versions": snapshot_envelope.get("state_vector_versions", snapshot_envelope.get("state_versions", {})),
            "risk_policy_version": risk_decision.risk_policy_version,
            "broker_truth_version": broker_truth_version,
            "idempotency_key": idempotency_key,
            "order_intent_fingerprint": _hash_payload({"plan": plan, "snapshot_id": snapshot_id}, 24),
            "lifecycle_state": lifecycle.state.value,
            "previous_state": "START",
            "next_state": OrderLifecycleState.INTENT_JOURNALED.value,
            "approval_status": "RISK_APPROVED",
            "rejection_reason": "",
            "protection_plan_id": protection_diag.get("protection_plan_id", ""),
        }
        ok, journal_id, journal_reason = self.journal.append(journal_event)
        if not ok:
            self.metrics["critical_journal_failure_count"] += 1
            self.idempotency_guard.release(idempotency_key, reason="CRITICAL_JOURNAL_WRITE_FAILED")
            try:
                lifecycle.fail_safe("CRITICAL_JOURNAL_WRITE_FAILED", {"journal_reason": journal_reason})
            except Exception:
                self.metrics["invalid_lifecycle_transition_count"] += 1
            return self._result(False, ["CRITICAL_JOURNAL_WRITE_FAILED", "ORDER_INTENT_NOT_JOURNALED"], mode, plan, snapshot_id, lifecycle, risk_decision, broker_truth_dict, protection_diag, idempotency_key, "", start, {"journal_reason": journal_reason})
        try:
            lifecycle.transition(OrderLifecycleState.INTENT_JOURNALED, "INTENT_JOURNALED", {"journal_id": journal_id})
            lifecycle.transition(OrderLifecycleState.RISK_APPROVED, "RISK_GATEWAY_APPROVED", risk_decision.diagnostics)
            if kill_policy.human_state == "HUMAN_APPROVED":
                lifecycle.transition(OrderLifecycleState.USER_APPROVED, "HUMAN_APPROVED")
            else:
                lifecycle.transition(OrderLifecycleState.AUTO_APPROVED, "AUTO_APPROVAL_ALLOWED")
            lifecycle.transition(OrderLifecycleState.ORDER_PREPARED, "ORDER_PREPARED", {"idempotency_key": idempotency_key})
            self._active_lifecycles[lifecycle.intent_id] = lifecycle
        except Exception as exc:
            self.metrics["invalid_lifecycle_transition_count"] += 1
            return self._result(False, ["INVALID_LIFECYCLE_TRANSITION", "ORDER_PREPARE_FAILED"], mode, plan, snapshot_id, lifecycle, risk_decision, broker_truth_dict, protection_diag, idempotency_key, journal_id, start, {"exception": str(exc)})
        live_allowed = False
        paper_allowed = mode in {"PAPER", "RESEARCH", "SHADOW"}
        if mode == "LIVE":
            if not self.live_trading_enabled:
                reasons.append("LIVE_ORDER_DISABLED")
            if self.live_dry_run_only:
                reasons.append("LIVE_ORDER_DRY_RUN_ONLY")
            live_allowed = self.live_trading_enabled and not self.live_dry_run_only
        parity_status = self._parity_status(mode=mode, risk_decision=risk_decision, lifecycle=lifecycle, broker_truth=broker_truth_dict, protection=protection_diag)
        if parity_status != "PAPER_LIVE_PARITY_OK":
            reasons.append("PAPER_LIVE_PARITY_VIOLATION")
        adapter_reached = (paper_allowed or live_allowed) and not reasons
        approved = adapter_reached
        if not approved:
            self.idempotency_guard.release(idempotency_key, reason="ORDER_SUBMIT_BLOCKED_BY_POLICY")
            try:
                lifecycle.fail_safe(reasons[0] if reasons else "ORDER_SUBMIT_BLOCKED_BY_POLICY", {"reasons": reasons})
            except Exception:
                self.metrics["invalid_lifecycle_transition_count"] += 1
        else:
            reasons.append("ORDER_AUTHORITY_APPROVED")
        return self._result(approved, list(dict.fromkeys(reasons or ["ORDER_AUTHORITY_APPROVED"])), mode, plan, snapshot_id, lifecycle, risk_decision, broker_truth_dict, protection_diag, idempotency_key, journal_id, start, {"kill_switch": asdict(kill_policy), "idempotency_reason": idempotency_reason}, adapter_boundary_reached=adapter_reached, parity_status=parity_status, live_order_call_allowed=live_allowed, paper_order_call_allowed=paper_allowed)

    def mark_adapter_submitted(self, authority_result: Phase7ExecutionAuthorityResult) -> Phase7ExecutionAuthorityResult:
        lifecycle = self._active_lifecycles.get(str(authority_result.intent_id))
        if lifecycle is None:
            self.metrics["invalid_lifecycle_transition_count"] += 1
            return replace(
                authority_result,
                approved=False,
                reason_codes=tuple(dict.fromkeys(("ORDER_AUTHORITY_BLOCKED", "ORDER_LIFECYCLE_STATE_MISSING", *authority_result.reason_codes))),
                adapter_boundary_reached=False,
            )
        try:
            lifecycle.transition(OrderLifecycleState.ORDER_SUBMITTED, "ORDER_SUBMITTED", {"adapter_boundary": authority_result.runtime_mode})
        except Exception as exc:
            self.metrics["invalid_lifecycle_transition_count"] += 1
            return replace(
                authority_result,
                approved=False,
                reason_codes=tuple(dict.fromkeys(("ORDER_AUTHORITY_BLOCKED", "INVALID_LIFECYCLE_TRANSITION", str(exc).split(":",1)[0], *authority_result.reason_codes))),
                lifecycle_state=lifecycle.state.value,
                lifecycle=lifecycle.to_dict(),
                adapter_boundary_reached=False,
            )
        updated = replace(authority_result, lifecycle_state=lifecycle.state.value, lifecycle=lifecycle.to_dict(), adapter_boundary_reached=True)
        self.last_result = updated
        return updated

    def record_adapter_result(self, result: Any, *, expected_quantity: int | None = None, authority_result: Phase7ExecutionAuthorityResult | None = None) -> dict[str, Any]:
        qty = int(expected_quantity if expected_quantity is not None else getattr(result, "quantity", 0) or 0)
        filled = int(getattr(result, "quantity", 0) or qty or 0)
        broker_order_id = ""
        paper_order_id = ""
        average_price = getattr(result, "entry_price", None)
        if isinstance(result, Mapping):
            broker_order_id = str(result.get("order_id") or result.get("broker_order_id") or "")
            paper_order_id = str(result.get("trade_id") or result.get("paper_order_id") or "")
            average_price = result.get("entry_price", result.get("average_price", average_price))
        else:
            broker_order_id = str(getattr(result, "order_id", getattr(result, "broker_order_id", "")) or "")
            paper_order_id = str(getattr(result, "trade_id", getattr(result, "paper_order_id", "")) or "")
        ok, reasons, diag = self.fill_reconciliation.verify(expected_qty=qty, filled_qty=filled, average_price=average_price, broker_order_id=broker_order_id, paper_order_id=paper_order_id)
        lifecycle = self._active_lifecycles.get(str(getattr(authority_result, "intent_id", "") or (self.last_result.intent_id if self.last_result else "")))
        lifecycle_reasons: list[str] = []
        if lifecycle is not None:
            try:
                if ok:
                    lifecycle.transition(OrderLifecycleState.FILLED, "FILL_VERIFIED", diag)
                    lifecycle.transition(OrderLifecycleState.PROTECTION_PENDING, "PROTECTION_PENDING", {})
                    lifecycle.transition(OrderLifecycleState.PROTECTION_VERIFIED, "PROTECTION_VERIFIED", {})
                else:
                    lifecycle.transition(OrderLifecycleState.PARTIAL_FILL, "PARTIAL_FILL_PENDING", diag)
                    lifecycle.transition(OrderLifecycleState.RECONCILIATION_REQUIRED, "RECONCILIATION_REQUIRED", diag)
            except Exception as exc:
                self.metrics["invalid_lifecycle_transition_count"] += 1
                lifecycle_reasons.append("INVALID_LIFECYCLE_TRANSITION")
                lifecycle_reasons.append(str(exc).split(":", 1)[0])
        repair_result = None
        if ok:
            self.metrics["fill_verified_count"] += 1
        else:
            self.metrics["fill_verification_failed_count"] += 1
            repair_result = self.queue_broker_truth_reconciliation(
                symbol=str(diag.get("symbol") or "UNKNOWN"),
                reason_codes=reasons,
                payload=diag,
            )
        if lifecycle is not None and self.last_result is not None:
            self.last_result = replace(self.last_result, lifecycle_state=lifecycle.state.value, lifecycle=lifecycle.to_dict())
        return {
            "fill_verified": ok,
            "reason_codes": list(dict.fromkeys([*reasons, *lifecycle_reasons])),
            "diagnostics": diag,
            "lifecycle_state": lifecycle.state.value if lifecycle else "ORDER_LIFECYCLE_STATE_MISSING",
            "lifecycle": lifecycle.to_dict() if lifecycle else {},
            "repair_queued": bool(repair_result and getattr(repair_result, "repair_queued", False)),
            "repair_result": repair_result.to_dict() if hasattr(repair_result, "to_dict") else repair_result,
            "reconciliation_error": self.last_reconciliation_error,
        }

    def queue_broker_truth_reconciliation(self, *, symbol: str, reason_codes: Sequence[str], payload: Mapping[str, Any] | None = None) -> Any | None:
        scheduler = self.api_repair_scheduler
        if scheduler is None or not hasattr(scheduler, "submit_repair"):
            return None
        try:
            return scheduler.submit_repair(
                repair_kind="BROKER_TRUTH_REPAIR",
                domain="BROKER_TRUTH",
                dedupe_key="BROKER_TRUTH_RECONCILIATION:" + str(symbol or "UNKNOWN").upper(),
                symbol=str(symbol or "UNKNOWN").upper(),
                payload={"reason_codes": list(reason_codes), **dict(payload or {})},
                requested_by_component="Phase7ExecutionGateway",
                current_decision_wait_allowed=False,
            )
        except Exception as exc:
            self.last_reconciliation_error = "RECONCILIATION_REPAIR_QUEUE_FAILED:" + str(exc).split("\\n", 1)[0][:160]
            self.metrics["reconciliation_required_count"] = self.metrics.get("reconciliation_required_count", 0) + 1
            return None

    def _parity_status(self, *, mode: str, risk_decision: RiskGatewayDecision, lifecycle: OrderLifecycleManager, broker_truth: Mapping[str, Any], protection: Mapping[str, Any]) -> str:
        if not self.parity_check_enabled:
            return "PAPER_LIVE_PARITY_NOT_REQUIRED"
        self.metrics["paper_live_parity_check_count"] += 1
        common = {
            "risk": bool(risk_decision.approved),
            "broker_truth": bool(broker_truth.get("approved")),
            "lifecycle": lifecycle.state.value in {OrderLifecycleState.ORDER_PREPARED.value, OrderLifecycleState.FAILED_SAFE_BLOCKED.value},
            "protection": bool(protection.get("protection_plan_id") or not self.protection_verifier.require_protection),
        }
        return "PAPER_LIVE_PARITY_OK" if all(common.values()) else "PAPER_LIVE_PARITY_VIOLATION"

    def _result(
        self,
        approved: bool,
        reasons: list[str],
        mode: str,
        plan: ExecutionPlan,
        snapshot_id: str,
        lifecycle: OrderLifecycleManager,
        risk_decision: RiskGatewayDecision,
        broker_truth_dict: Mapping[str, Any],
        protection_diag: Mapping[str, Any],
        idempotency_key: str,
        journal_id: str,
        start_perf: float,
        diagnostics: Mapping[str, Any],
        *,
        adapter_boundary_reached: bool = False,
        parity_status: str = "NOT_EVALUATED",
        live_order_call_allowed: bool = False,
        paper_order_call_allowed: bool = False,
    ) -> Phase7ExecutionAuthorityResult:
        self.metrics["lifecycle_transition_count"] = self.metrics.get("lifecycle_transition_count", 0) + len(lifecycle.transitions)
        if broker_truth_dict.get("fresh") is False:
            self.metrics["broker_truth_stale_count"] += 1
        if broker_truth_dict.get("position_mismatch") or broker_truth_dict.get("order_mismatch"):
            self.metrics["broker_truth_mismatch_count"] += 1
        if broker_truth_dict.get("orphan_order_detected"):
            self.metrics["orphan_order_detected_count"] += 1
        if broker_truth_dict.get("orphan_position_detected"):
            self.metrics["orphan_position_detected_count"] += 1
        if broker_truth_dict.get("reconciliation_required"):
            self.metrics["reconciliation_required_count"] += 1
        metrics = {
            **dict(self.metrics),
            **self.idempotency_guard.metrics(),
            **self.journal.metrics(),
            "risk_gateway_ms": risk_decision.risk_gateway_ms,
            "broker_truth_age_ms": broker_truth_dict.get("age_ms", None),
            "broker_truth_version": broker_truth_dict.get("version", ""),
            "execution_gateway_ms": round((time.perf_counter() - start_perf) * 1000.0, 3),
        }
        normalized = [r for r in reasons if r]
        if not approved and "ORDER_AUTHORITY_BLOCKED" not in normalized:
            normalized.insert(0, "ORDER_AUTHORITY_BLOCKED")
        result = Phase7ExecutionAuthorityResult(
            approved=approved,
            reason_codes=tuple(dict.fromkeys(normalized)),
            runtime_mode=mode,
            decision_id=str(getattr(plan, "decision_id", "")),
            snapshot_id=snapshot_id,
            intent_id=lifecycle.intent_id,
            idempotency_key=idempotency_key,
            journal_id=journal_id,
            lifecycle_state=lifecycle.state.value,
            lifecycle=lifecycle.to_dict(),
            risk_decision=risk_decision.to_dict(),
            broker_truth=broker_truth_dict,
            protection=dict(protection_diag),
            metrics=metrics,
            diagnostics=_redact(dict(diagnostics or {})),
            adapter_boundary_reached=adapter_boundary_reached,
            paper_live_parity_status=parity_status,
            live_order_call_allowed=live_order_call_allowed,
            paper_order_call_allowed=paper_order_call_allowed,
        )
        self.last_result = result
        return result

    def system_health_snapshot(self) -> dict[str, Any]:
        last = self.last_result.to_dict() if self.last_result else {}
        return {
            "schema_version": "phase7_order_authority_health.v1",
            "risk_gateway": last.get("risk_decision", {}),
            "broker_truth": last.get("broker_truth", {}),
            "kill_switch_state": (last.get("diagnostics", {}).get("kill_switch", {}) or {}).get("state", "UNKNOWN"),
            "human_approval_state": (last.get("diagnostics", {}).get("kill_switch", {}) or {}).get("human_state", "UNKNOWN"),
            "idempotency_status": {"last_key": last.get("idempotency_key", ""), **self.idempotency_guard.metrics()},
            "lifecycle_state": last.get("lifecycle_state", "UNKNOWN"),
            "journal_health": self.journal.metrics(),
            "protection_verification": last.get("protection", {}),
            "fill_verification": last.get("diagnostics", {}).get("fill_verification", {}),
            "reconciliation_status": last.get("broker_truth", {}).get("reconciliation_required", False),
            "reconciliation_error": self.last_reconciliation_error,
            "orphan_order_position_status": {
                "orphan_order_detected": last.get("broker_truth", {}).get("orphan_order_detected", False),
                "orphan_position_detected": last.get("broker_truth", {}).get("orphan_position_detected", False),
            },
            "paper_live_parity_status": last.get("paper_live_parity_status", "UNKNOWN"),
            "metrics": dict(self.metrics),
        }
