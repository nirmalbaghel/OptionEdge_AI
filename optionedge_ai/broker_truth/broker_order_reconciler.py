from __future__ import annotations
from typing import Any, Dict, Iterable, List

OPEN_STATUSES = {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED", "OPEN PENDING", "MODIFY PENDING", "CANCEL PENDING"}
PARTIAL_STATUSES = {"PARTIAL", "PARTIALLY FILLED"}
REJECTED_STATUSES = {"REJECTED", "CANCELLED"}

def _up(v: Any) -> str:
    return str(v or "").upper().strip()

class BrokerOrderReconciler:
    def classify(self, orders: Iterable[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        out = {"open_orders": [], "partial_orders": [], "rejected_orders": [], "completed_orders": []}
        for order in orders or []:
            if not isinstance(order, dict):
                continue
            status = _up(order.get("status"))
            pending = float(order.get("pending_quantity") or 0)
            filled = float(order.get("filled_quantity") or order.get("quantity") or 0) - pending
            if status in OPEN_STATUSES or pending > 0 and status not in {"COMPLETE"}:
                out["open_orders"].append(order)
            elif status in PARTIAL_STATUSES or (filled > 0 and pending > 0):
                out["partial_orders"].append(order)
            elif status in REJECTED_STATUSES:
                out["rejected_orders"].append(order)
            elif status == "COMPLETE":
                out["completed_orders"].append(order)
        return out
