from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4

from optionedge_ai.state_store.state_store import JsonStateStore
from optionedge_ai.emergency.kill_switch_engine import KillSwitchEngine
from optionedge_ai.order_supervisor.order_supervisor import OrderSupervisor
from optionedge_ai.position_supervisor.position_limit_enforcer import LivePositionLimitEnforcer


@dataclass(frozen=True)
class DisasterRecoveryReport:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    timestamp: str
    approved: bool
    recovery_status: str
    actions: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    broker_positions: List[Dict[str, Any]] = field(default_factory=list)
    broker_orders: List[Dict[str, Any]] = field(default_factory=list)


class DisasterRecoveryManager:
    """Boot-time and runtime disaster recovery controller.

    Recovery is intentionally conservative: if the system restarts and detects
    open broker risk that is not confidently owned by current state, it pauses
    trading and can optionally trip the kill switch.
    """

    SCHEMA_VERSION = "5.0.0"

    def __init__(self, broker: Any, state_store: JsonStateStore, kill_switch: KillSwitchEngine, settings: Any):
        self.broker = broker
        self.state_store = state_store
        self.kill_switch = kill_switch
        self.settings = settings
        self.order_supervisor = OrderSupervisor(broker, int(settings.get("order_supervisor.max_open_age_seconds", 30)))
        self.position_enforcer = LivePositionLimitEnforcer(broker, settings)

    def boot_check(self) -> DisasterRecoveryReport:
        positions = self._positions()
        orders = self._orders()
        active_positions = [p for p in positions if int(float(p.get("quantity", 0) or 0)) != 0]
        active_orders = [o for o in orders if str(o.get("status", "")).upper() in {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}]
        reasons: List[str] = []
        actions: List[str] = []
        approved = True

        if active_orders:
            approved = False
            reasons.append(f"Boot detected {len(active_orders)} active broker orders")
            actions.append("TRADING_PAUSED_PENDING_ORDER_REVIEW")
        if active_positions and bool(self.settings.get("recovery.pause_on_open_positions_at_boot", True)):
            approved = False
            reasons.append(f"Boot detected {len(active_positions)} open broker positions")
            actions.append("TRADING_PAUSED_POSITION_REVIEW")

        order_report = self.order_supervisor.evaluate()
        if not order_report.approved:
            approved = False
            reasons.extend(order_report.reasons)
            actions.append("ORDER_SUPERVISOR_BLOCK")

        limit_report = self.position_enforcer.evaluate_current()
        if not limit_report.approved:
            approved = False
            reasons.extend(limit_report.reasons)
            actions.append("POSITION_LIMIT_BLOCK")

        if not approved:
            self.kill_switch.pause_trading("; ".join(reasons), source="DISASTER_RECOVERY")

        def mutate(state):
            state.last_recovery_status = "APPROVED" if approved else "REVIEW_REQUIRED"
            state.pending_order_ids = [str(o.get("order_id") or "") for o in active_orders if o.get("order_id")]
            state.broker_position_signature = self._position_signature(active_positions)
            state.append_event("DISASTER_RECOVERY", "Boot recovery check completed", {"approved": approved, "reasons": reasons, "actions": actions})
        self.state_store.update(mutate)

        return DisasterRecoveryReport(self.SCHEMA_VERSION, "", "", str(uuid4()), datetime.now().isoformat(), approved, "APPROVED" if approved else "REVIEW_REQUIRED", actions, reasons, active_positions, active_orders)

    def runtime_check(self, decision_id: str = "") -> DisasterRecoveryReport:
        order_report = self.order_supervisor.evaluate(decision_id=decision_id)
        limit_report = self.position_enforcer.evaluate_current(decision_id=decision_id)
        reasons = list(order_report.reasons) + list(limit_report.reasons)
        approved = order_report.approved and limit_report.approved
        actions: List[str] = []
        if not approved:
            actions.append("TRADING_PAUSED_RUNTIME_RISK")
            self.kill_switch.pause_trading("; ".join(reasons), source="RUNTIME_SUPERVISOR")
        return DisasterRecoveryReport(self.SCHEMA_VERSION, decision_id, "", str(uuid4()), datetime.now().isoformat(), approved, "OK" if approved else "REVIEW_REQUIRED", actions, reasons, self._positions(), self._orders())

    def _positions(self) -> List[Dict[str, Any]]:
        try:
            return list(self.broker.positions())
        except Exception:
            return []

    def _orders(self) -> List[Dict[str, Any]]:
        try:
            return list(self.broker.orders())
        except Exception:
            return []

    def _position_signature(self, positions: List[Dict[str, Any]]) -> str:
        parts = []
        for p in sorted(positions, key=lambda x: str(x.get("tradingsymbol", ""))):
            parts.append(f"{p.get('exchange')}:{p.get('tradingsymbol')}:{p.get('quantity')}")
        return "|".join(parts)
