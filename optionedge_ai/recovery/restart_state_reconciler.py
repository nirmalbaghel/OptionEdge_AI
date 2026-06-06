from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4

from optionedge_ai.state_store.state_store import JsonStateStore
from optionedge_ai.unified_truth.unified_recovery_truth import UnifiedRecoveryRestartAuthority


@dataclass(frozen=True)
class RestartReconciliationReport:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    timestamp: str
    approved: bool
    reasons: List[str] = field(default_factory=list)
    state_summary: Dict[str, Any] = field(default_factory=dict)
    broker_summary: Dict[str, Any] = field(default_factory=dict)
    recovery_status: str = "UNKNOWN"
    recovery_action: str = "WAIT"
    recovery_score: float = 0.0
    recovery_reason: str = ""
    startup_reconciliation_required: bool = True
    broker_reconciled: bool = False
    open_position_count: int = 0
    pending_order_count: int = 0
    unprotected_position_count: int = 0
    capital_resync_required: bool = False
    last_truth_snapshot_restored: bool = False


class RestartStateReconciler:
    """Compares persisted runtime state with broker state after restart."""

    SCHEMA_VERSION = "5.0.0"

    def __init__(self, broker: Any, state_store: JsonStateStore):
        self.broker = broker
        self.state_store = state_store
        self.recovery_authority = UnifiedRecoveryRestartAuthority()

    def reconcile(self) -> RestartReconciliationReport:
        state = self.state_store.load()
        positions = self._positions()
        orders = self._orders()
        open_positions = [p for p in positions if int(float(p.get("quantity", 0) or 0)) != 0]
        pending_orders = [o for o in orders if str(o.get("status", "")).upper() in {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}]
        reasons: List[str] = []
        if state.kill_switch_active:
            reasons.append(f"Persisted kill switch active: {state.kill_switch_reason}")
        if pending_orders:
            reasons.append(f"Broker has {len(pending_orders)} pending orders after restart")
        if open_positions and not state.open_trade_ids:
            reasons.append(f"Broker has {len(open_positions)} open positions but state has no open trade ids")
        approved = not reasons
        state_summary = {"kill_switch_active": state.kill_switch_active, "trading_enabled": state.trading_enabled, "open_trade_ids": state.open_trade_ids, "pending_order_ids": state.pending_order_ids}
        broker_summary = {"open_positions": open_positions, "pending_orders": pending_orders}
        recovery = self.recovery_authority.evaluate_record("restart_state_reconciliation", {
            "approved": approved,
            "reasons": "; ".join(reasons),
            "state_summary.open_trade_ids": state.open_trade_ids,
            "state_summary.pending_order_ids": state.pending_order_ids,
            "broker_summary.open_positions": open_positions,
            "broker_summary.pending_orders": pending_orders,
            "open_position_count": len(open_positions),
            "pending_order_count": len(pending_orders),
            "broker_reconciled": approved,
            "last_truth_snapshot_restored": True,
        })
        return RestartReconciliationReport(
            self.SCHEMA_VERSION, "", "", str(uuid4()), datetime.now().isoformat(), approved, reasons,
            state_summary,
            broker_summary,
            recovery.recovery_status,
            recovery.recovery_action,
            recovery.recovery_score,
            recovery.recovery_reason,
            recovery.startup_reconciliation_required,
            recovery.broker_reconciled,
            recovery.open_position_count,
            recovery.pending_order_count,
            recovery.unprotected_position_count,
            recovery.capital_resync_required,
            recovery.last_truth_snapshot_restored,
        )

    def _positions(self) -> List[Dict[str, Any]]:
        try: return list(self.broker.positions())
        except Exception: return []

    def _orders(self) -> List[Dict[str, Any]]:
        try: return list(self.broker.orders())
        except Exception: return []
