from __future__ import annotations

import time
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Mapping

from optionedge_ai.contracts.enums import TradingMode


class OrderIntentLifecycleState(str, Enum):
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
    PROTECTION_REQUIRED = "PROTECTION_REQUIRED"  # legacy alias retained for compatibility
    PROTECTION_PLACED = "PROTECTION_PLACED"  # legacy alias retained for compatibility
    POSITION_MONITORING = "POSITION_MONITORING"
    EXIT_REQUESTED = "EXIT_REQUESTED"
    EXIT_SIGNALLED = "EXIT_SIGNALLED"  # legacy alias retained for compatibility
    EXIT_SUBMITTED = "EXIT_SUBMITTED"
    EXIT_FILLED = "EXIT_FILLED"
    EXITED = "EXITED"  # legacy alias retained for compatibility
    CANCEL_REQUESTED = "CANCEL_REQUESTED"
    CANCELLED = "CANCELLED"
    RECONCILIATION_REQUIRED = "RECONCILIATION_REQUIRED"
    ORPHAN_ORDER_DETECTED = "ORPHAN_ORDER_DETECTED"
    ORPHAN_POSITION_DETECTED = "ORPHAN_POSITION_DETECTED"
    CLOSED = "CLOSED"
    RECONCILED = "RECONCILED"  # legacy alias retained for compatibility
    FAILED_SAFE_BLOCKED = "FAILED_SAFE_BLOCKED"
    FAILED_RECOVERY_REQUIRED = "FAILED_RECOVERY_REQUIRED"  # legacy alias retained for compatibility


TERMINAL_ORDER_LIFECYCLE_STATES = frozenset(
    {
        OrderIntentLifecycleState.CLOSED,
        OrderIntentLifecycleState.RECONCILED,
        OrderIntentLifecycleState.FAILED_SAFE_BLOCKED,
        OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED,
    }
)


ORDER_LIFECYCLE_ALLOWED_TRANSITIONS: dict[OrderIntentLifecycleState, frozenset[OrderIntentLifecycleState]] = {
    OrderIntentLifecycleState.INTENT_CREATED: frozenset({OrderIntentLifecycleState.INTENT_JOURNALED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.INTENT_JOURNALED: frozenset({OrderIntentLifecycleState.RISK_APPROVED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.RISK_APPROVED: frozenset({OrderIntentLifecycleState.USER_APPROVED, OrderIntentLifecycleState.AUTO_APPROVED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.USER_APPROVED: frozenset({OrderIntentLifecycleState.ORDER_PREPARED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.AUTO_APPROVED: frozenset({OrderIntentLifecycleState.ORDER_PREPARED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.ORDER_PREPARED: frozenset({OrderIntentLifecycleState.ORDER_SUBMITTED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.ORDER_SUBMITTED: frozenset({OrderIntentLifecycleState.BROKER_ACCEPTED, OrderIntentLifecycleState.BROKER_REJECTED, OrderIntentLifecycleState.PARTIAL_FILL, OrderIntentLifecycleState.FILLED, OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.BROKER_ACCEPTED: frozenset({OrderIntentLifecycleState.PARTIAL_FILL, OrderIntentLifecycleState.FILLED, OrderIntentLifecycleState.CANCEL_REQUESTED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.BROKER_REJECTED: frozenset({OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.CLOSED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.PARTIAL_FILL: frozenset({OrderIntentLifecycleState.FILLED, OrderIntentLifecycleState.PROTECTION_PENDING, OrderIntentLifecycleState.PROTECTION_REQUIRED, OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.FILLED: frozenset({OrderIntentLifecycleState.PROTECTION_PENDING, OrderIntentLifecycleState.PROTECTION_VERIFIED, OrderIntentLifecycleState.PROTECTION_MISSING, OrderIntentLifecycleState.PROTECTION_REQUIRED, OrderIntentLifecycleState.PROTECTION_PLACED, OrderIntentLifecycleState.POSITION_MONITORING, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.PROTECTION_PENDING: frozenset({OrderIntentLifecycleState.PROTECTION_VERIFIED, OrderIntentLifecycleState.PROTECTION_MISSING, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.PROTECTION_VERIFIED: frozenset({OrderIntentLifecycleState.EXIT_REQUESTED, OrderIntentLifecycleState.EXIT_SIGNALLED, OrderIntentLifecycleState.CANCEL_REQUESTED, OrderIntentLifecycleState.CLOSED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.PROTECTION_MISSING: frozenset({OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.PROTECTION_REQUIRED: frozenset({OrderIntentLifecycleState.PROTECTION_PLACED, OrderIntentLifecycleState.PROTECTION_PENDING, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.PROTECTION_PLACED: frozenset({OrderIntentLifecycleState.POSITION_MONITORING, OrderIntentLifecycleState.PROTECTION_VERIFIED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.POSITION_MONITORING: frozenset({OrderIntentLifecycleState.EXIT_REQUESTED, OrderIntentLifecycleState.EXIT_SIGNALLED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.EXIT_REQUESTED: frozenset({OrderIntentLifecycleState.EXIT_SUBMITTED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.EXIT_SIGNALLED: frozenset({OrderIntentLifecycleState.EXIT_SUBMITTED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.EXIT_SUBMITTED: frozenset({OrderIntentLifecycleState.EXIT_FILLED, OrderIntentLifecycleState.EXITED, OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.EXIT_FILLED: frozenset({OrderIntentLifecycleState.CLOSED, OrderIntentLifecycleState.RECONCILED, OrderIntentLifecycleState.RECONCILIATION_REQUIRED}),
    OrderIntentLifecycleState.EXITED: frozenset({OrderIntentLifecycleState.RECONCILED, OrderIntentLifecycleState.CLOSED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.CANCEL_REQUESTED: frozenset({OrderIntentLifecycleState.CANCELLED, OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.CANCELLED: frozenset({OrderIntentLifecycleState.CLOSED, OrderIntentLifecycleState.RECONCILED, OrderIntentLifecycleState.RECONCILIATION_REQUIRED}),
    OrderIntentLifecycleState.RECONCILIATION_REQUIRED: frozenset({OrderIntentLifecycleState.CLOSED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED, OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED}),
    OrderIntentLifecycleState.ORPHAN_ORDER_DETECTED: frozenset({OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderIntentLifecycleState.ORPHAN_POSITION_DETECTED: frozenset({OrderIntentLifecycleState.RECONCILIATION_REQUIRED, OrderIntentLifecycleState.FAILED_SAFE_BLOCKED}),
    OrderIntentLifecycleState.CLOSED: frozenset(),
    OrderIntentLifecycleState.RECONCILED: frozenset(),
    OrderIntentLifecycleState.FAILED_SAFE_BLOCKED: frozenset(),
    OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED: frozenset(),
}


@dataclass(frozen=True)
class OrderLifecycleTransitionRecord:
    from_state: str
    to_state: str
    reason: str
    timestamp: str
    monotonic_time: float
    evidence: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["evidence"] = dict(self.evidence or {})
        return row


@dataclass(frozen=True)
class OrderLifecycleEvaluation:
    intent_id: str
    decision_id: str
    mode: str
    state: str
    approved_for_order_preparation: bool
    approved_for_submission: bool
    reason_codes: tuple[str, ...]
    missing_gates: tuple[str, ...]
    blocked_gates: tuple[str, ...]
    transition_log: tuple[OrderLifecycleTransitionRecord, ...]
    order_api_call_allowed: bool
    live_order_allowed: bool
    paper_order_allowed: bool
    trade_hot_path: bool = False
    current_decision_waits_for_repair: bool = False
    schema_version: str = "order_lifecycle_state_machine.v1"

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "decision_id": self.decision_id,
            "mode": self.mode,
            "state": self.state,
            "approved_for_order_preparation": self.approved_for_order_preparation,
            "approved_for_submission": self.approved_for_submission,
            "reason_codes": list(self.reason_codes),
            "missing_gates": list(self.missing_gates),
            "blocked_gates": list(self.blocked_gates),
            "transition_log": [row.to_dict() for row in self.transition_log],
            "order_api_call_allowed": self.order_api_call_allowed,
            "live_order_allowed": self.live_order_allowed,
            "paper_order_allowed": self.paper_order_allowed,
            "trade_hot_path": self.trade_hot_path,
            "current_decision_waits_for_repair": self.current_decision_waits_for_repair,
            "schema_version": self.schema_version,
        }


class OrderLifecycleTransitionError(RuntimeError):
    pass


class OrderLifecycleStateMachine:
    def __init__(self, *, intent_id: str = "", decision_id: str = "", mode: str = "UNKNOWN") -> None:
        self.intent_id = intent_id or f"OI-{datetime.now().strftime('%Y%m%d-%H%M%S-%f')}-{uuid.uuid4().hex[:8]}"
        self.decision_id = str(decision_id or "NO_DECISION")
        self.mode = str(mode or "UNKNOWN").upper()
        self.state = OrderIntentLifecycleState.INTENT_CREATED
        self._transition_log: list[OrderLifecycleTransitionRecord] = [
            OrderLifecycleTransitionRecord(
                from_state="START",
                to_state=self.state.value,
                reason="ORDER_INTENT_CREATED",
                timestamp=datetime.now().isoformat(timespec="milliseconds"),
                monotonic_time=time.monotonic(),
                evidence={"decision_id": self.decision_id, "mode": self.mode},
            )
        ]

    @property
    def transition_log(self) -> tuple[OrderLifecycleTransitionRecord, ...]:
        return tuple(self._transition_log)

    def transition(self, target: OrderIntentLifecycleState | str, reason: str, evidence: Mapping[str, Any] | None = None) -> None:
        target_state = target if isinstance(target, OrderIntentLifecycleState) else OrderIntentLifecycleState(str(target))
        allowed = ORDER_LIFECYCLE_ALLOWED_TRANSITIONS.get(self.state, frozenset())
        if target_state not in allowed:
            raise OrderLifecycleTransitionError(f"INVALID_ORDER_LIFECYCLE_TRANSITION:{self.state.value}_TO_{target_state.value}")
        previous = self.state
        self.state = target_state
        self._transition_log.append(
            OrderLifecycleTransitionRecord(
                from_state=previous.value,
                to_state=target_state.value,
                reason=str(reason or "ORDER_LIFECYCLE_TRANSITION"),
                timestamp=datetime.now().isoformat(timespec="milliseconds"),
                monotonic_time=time.monotonic(),
                evidence=dict(evidence or {}),
            )
        )

    def fail_recovery_required(self, reason: str, evidence: Mapping[str, Any] | None = None) -> None:
        if self.state in TERMINAL_ORDER_LIFECYCLE_STATES:
            return
        self.transition(OrderIntentLifecycleState.FAILED_RECOVERY_REQUIRED, reason, evidence or {})

    def to_dict(self) -> dict[str, Any]:
        return {
            "intent_id": self.intent_id,
            "decision_id": self.decision_id,
            "mode": self.mode,
            "state": self.state.value,
            "transition_log": [row.to_dict() for row in self.transition_log],
            "allowed_next_states": [row.value for row in ORDER_LIFECYCLE_ALLOWED_TRANSITIONS.get(self.state, frozenset())],
            "schema_version": "order_lifecycle_state_machine.v1",
        }


class OrderLifecycleParityGuard:
    """PAPER/LIVE order-permission guard using one readiness contract.

    Strategy approval is only a signal.  This guard keeps order preparation
    behind decision truth, data truth, risk, broker truth, idempotency, kill
    switch, human override and audit/replay gates before either PAPER or LIVE can
    proceed.
    """

    REQUIRED_GATES = (
        "decision_truth",
        "data_truth",
        "risk_gateway",
        "broker_truth",
        "idempotency",
        "kill_switch",
        "human_override",
        "audit_replay",
    )

    def evaluate(
        self,
        *,
        decision_id: str = "",
        mode: str = "PAPER",
        readiness: Mapping[str, Any] | None = None,
        valid_until_monotonic: float | None = None,
        now_monotonic: float | None = None,
        user_approved: bool | None = None,
    ) -> OrderLifecycleEvaluation:
        mode_value = _mode_value(mode)
        readiness = dict(readiness or {})
        sm = OrderLifecycleStateMachine(decision_id=decision_id, mode=mode_value)
        missing: list[str] = []
        blocked: list[str] = []
        reasons: list[str] = []
        now = time.monotonic() if now_monotonic is None else float(now_monotonic)
        if valid_until_monotonic is not None and now > float(valid_until_monotonic):
            blocked.append("order_intent_ttl")
            reasons.append("ORDER_INTENT_EXPIRED")
        for gate in self.REQUIRED_GATES:
            status = readiness.get(gate, True)
            if status is None:
                missing.append(gate)
                reasons.append(f"{gate.upper()}_MISSING")
            elif _blocked(status):
                blocked.append(gate)
                reasons.append(f"{gate.upper()}_BLOCKED")
        approved = not missing and not blocked
        try:
            sm.transition(OrderIntentLifecycleState.INTENT_JOURNALED, "ORDER_INTENT_JOURNALED", {"minimal_critical_journal": True})
            if approved:
                sm.transition(OrderIntentLifecycleState.RISK_APPROVED, "RISK_AND_ORDER_GATES_APPROVED", {"gates": self.REQUIRED_GATES})
                approval_state = OrderIntentLifecycleState.USER_APPROVED if user_approved is True else OrderIntentLifecycleState.AUTO_APPROVED
                sm.transition(approval_state, "ORDER_APPROVAL_RECORDED", {"user_approved": user_approved is True})
                sm.transition(OrderIntentLifecycleState.ORDER_PREPARED, "ORDER_PREPARED_AFTER_PARITY_GATES", {"mode": mode_value})
            else:
                sm.fail_recovery_required(reasons[0] if reasons else "ORDER_LIFECYCLE_GATE_BLOCKED", {"missing_gates": missing, "blocked_gates": blocked})
        except OrderLifecycleTransitionError as exc:
            reasons.append(str(exc))
            blocked.append("order_lifecycle")
        live_allowed = bool(approved and mode_value == TradingMode.LIVE.value)
        paper_allowed = bool(approved and mode_value in {TradingMode.PAPER.value, TradingMode.SHADOW.value, TradingMode.RESEARCH.value})
        return OrderLifecycleEvaluation(
            intent_id=sm.intent_id,
            decision_id=str(decision_id or "NO_DECISION"),
            mode=mode_value,
            state=sm.state.value,
            approved_for_order_preparation=approved,
            approved_for_submission=approved,
            reason_codes=tuple(dict.fromkeys(reasons or ["ORDER_LIFECYCLE_READY"])),
            missing_gates=tuple(dict.fromkeys(missing)),
            blocked_gates=tuple(dict.fromkeys(blocked)),
            transition_log=sm.transition_log,
            order_api_call_allowed=live_allowed,
            live_order_allowed=live_allowed,
            paper_order_allowed=paper_allowed,
        )

    def evaluate_plan(self, plan: Any, *, valid_until_monotonic: float | None = None) -> OrderLifecycleEvaluation:
        readiness = {
            "decision_truth": _plan_gate(plan, "decision_truth_ready", default=True),
            "data_truth": _plan_gate(plan, "data_truth_ready", default=True),
            "risk_gateway": _plan_gate(plan, "risk_gateway_ready", default=True),
            "broker_truth": _plan_gate(plan, "broker_truth_ready", default=True),
            "idempotency": _plan_gate(plan, "idempotency_ready", default=True),
            "kill_switch": _plan_gate(plan, "kill_switch_allows_trading", default=True),
            "human_override": _plan_gate(plan, "human_override_allows_trading", default=True),
            "audit_replay": _plan_gate(plan, "audit_replay_ready", default=True),
        }
        return self.evaluate(
            decision_id=str(getattr(plan, "decision_id", "") or ""),
            mode=_mode_value(getattr(plan, "mode", "PAPER")),
            readiness=readiness,
            valid_until_monotonic=valid_until_monotonic,
            user_approved=_plan_user_approved(plan),
        )


def _mode_value(mode: Any) -> str:
    return str(getattr(mode, "value", mode) or "PAPER").upper()


def _plan_gate(plan: Any, name: str, *, default: bool) -> Any:
    if hasattr(plan, name):
        return getattr(plan, name)
    diagnostics = getattr(plan, "diagnostics", None)
    if isinstance(diagnostics, Mapping) and name in diagnostics:
        return diagnostics.get(name)
    return default


def _plan_user_approved(plan: Any) -> bool | None:
    remarks = [str(x).upper() for x in (getattr(plan, "remarks", []) or [])]
    if any("USER_APPROVED" in row or "MANUAL_APPROVED" in row for row in remarks):
        return True
    if any("AUTO_APPROVED" in row for row in remarks):
        return False
    return None


def _blocked(value: Any) -> bool:
    if isinstance(value, Mapping):
        status = str(value.get("status") or value.get("state") or value.get("readiness_state") or "").upper()
        if status in {"BLOCK", "BLOCKED", "FAIL", "FAILED", "HARD_BLOCK", "DATA_UNSAFE", "EXPIRED"}:
            return True
        if "approved" in value:
            return not bool(value.get("approved"))
        return False
    if isinstance(value, str):
        return value.strip().upper() in {"BLOCK", "BLOCKED", "FAIL", "FAILED", "HARD_BLOCK", "DATA_UNSAFE", "EXPIRED", "NO", "FALSE"}
    return not bool(value)
