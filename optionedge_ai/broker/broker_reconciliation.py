from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ExecutionPlan

@dataclass
class ReconciliationResult:
    approved: bool
    reasons: List[str]
    broker_orders: List[Dict[str, Any]]
    broker_positions: List[Dict[str, Any]]

class BrokerReconciliationEngine:
    """Compares intended plan with broker orders/positions after execution."""
    def __init__(self, kite: Any):
        self.kite = kite

    def reconcile(self, plan: ExecutionPlan) -> ReconciliationResult:
        if self.kite is None:
            return ReconciliationResult(False, ["Kite client unavailable for reconciliation"], [], [])
        try:
            orders = self.kite.orders()
        except Exception as exc:
            return ReconciliationResult(False, [f"Could not fetch orders: {exc!r}"], [], [])
        try:
            positions = self.kite.positions().get("net", [])
        except Exception as exc:
            return ReconciliationResult(False, [f"Could not fetch positions: {exc!r}"], orders, [])
        missing = []
        for leg in plan.legs:
            if leg.tradingsymbol and not any(o.get("tradingsymbol")==leg.tradingsymbol for o in orders):
                missing.append(leg.tradingsymbol)
        reasons = ["Reconciliation completed"] if not missing else [f"Missing broker orders for: {missing}"]
        return ReconciliationResult(not missing, reasons, orders, positions)
