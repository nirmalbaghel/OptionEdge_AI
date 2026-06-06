from __future__ import annotations
from typing import Any, Dict, Iterable, List
from .models import BrokerTruthDifference, BrokerTruthReport
from .broker_position_reconciler import BrokerPositionReconciler
from .broker_order_reconciler import BrokerOrderReconciler

class BrokerTruthReconciler:
    """Professional fail-closed broker truth gate for PAPER and LIVE.

    PAPER can pass empty broker snapshots when broker verification is disabled,
    but LIVE/RESTRICTED should feed real broker positions/orders and fail closed
    on unreadable/mismatched truth.
    """
    def __init__(self, config: Dict[str, Any] | None = None) -> None:
        self.cfg = config or {}
        self.qty_tolerance = int(self.cfg.get("quantity_tolerance", 0))
        self.price_tolerance_pct = float(self.cfg.get("avg_price_tolerance_pct", 1.0))
        self.pnl_tolerance = float(self.cfg.get("pnl_tolerance", 25.0))
        self.block_on_open_orders = bool(self.cfg.get("block_on_open_orders", True))
        self.block_on_unreadable = bool(self.cfg.get("block_on_unreadable", True))
        self.pos = BrokerPositionReconciler()
        self.orders = BrokerOrderReconciler()

    def reconcile(self, *, internal_positions: Iterable[Dict[str, Any]], broker_positions: Iterable[Dict[str, Any]] | None, broker_orders: Iterable[Dict[str, Any]] | None, broker_readable: bool = True, mode: str = "PAPER") -> BrokerTruthReport:
        diffs: List[BrokerTruthDifference] = []
        mode_u = str(mode or "PAPER").upper()
        if not broker_readable and self.block_on_unreadable and mode_u in {"LIVE", "RESTRICTED"}:
            return BrokerTruthReport(approved=False, status="BLOCKED", score=0.0, action="PAUSE_TRADING", reason="Broker truth unreadable; fail-closed to avoid hidden live exposure.", differences=[BrokerTruthDifference("CRITICAL", "BROKER_UNREADABLE", "ALL", action="PAUSE_TRADING", reason="positions/orders read failed")])
        internal = self.pos.aggregate(internal_positions or [])
        broker = self.pos.aggregate(broker_positions or [])
        all_keys = sorted(set(internal) | set(broker))
        for key in all_keys:
            i = internal.get(key, {"quantity": 0, "average_price": 0.0, "pnl": 0.0})
            b = broker.get(key, {"quantity": 0, "average_price": 0.0, "pnl": 0.0})
            inst = key[2]
            if abs(int(i.get("quantity", 0)) - int(b.get("quantity", 0))) > self.qty_tolerance:
                diffs.append(BrokerTruthDifference("CRITICAL", "QUANTITY_MISMATCH", inst, i.get("quantity"), b.get("quantity"), "PAUSE_TRADING", "Internal quantity does not match broker quantity."))
            avg_i = float(i.get("average_price") or 0.0); avg_b = float(b.get("average_price") or 0.0)
            if avg_i > 0 and avg_b > 0:
                pct = abs(avg_i - avg_b) / avg_i * 100.0
                if pct > self.price_tolerance_pct:
                    diffs.append(BrokerTruthDifference("HIGH", "AVG_PRICE_MISMATCH", inst, avg_i, avg_b, "REVIEW", f"Average price differs by {pct:.2f}%"))
            pnl_diff = round(float(i.get("pnl") or 0.0) - float(b.get("pnl") or 0.0), 2)
            if abs(pnl_diff) > self.pnl_tolerance:
                diffs.append(BrokerTruthDifference("HIGH", "PNL_MISMATCH", inst, i.get("pnl"), b.get("pnl"), "PAUSE_TRADING", f"P&L diff {pnl_diff} exceeds tolerance {self.pnl_tolerance}"))
        order_state = self.orders.classify(broker_orders or [])
        if self.block_on_open_orders and order_state["open_orders"]:
            for o in order_state["open_orders"][:10]:
                diffs.append(BrokerTruthDifference("HIGH", "OPEN_BROKER_ORDER", str(o.get("tradingsymbol") or o.get("instrument") or "UNKNOWN"), o.get("pending_quantity", ""), o.get("status", ""), "BLOCK_NEW_TRADES", "Open broker order exists; avoid overlapping actions.", order_id=str(o.get("order_id") or "")))
        approved = not any(d.severity in {"CRITICAL", "HIGH"} and d.action in {"PAUSE_TRADING", "BLOCK_NEW_TRADES"} for d in diffs)
        score = max(0.0, 100.0 - len(diffs) * 18.0)
        return BrokerTruthReport(approved=approved, status="SAFE" if approved else "BLOCKED", score=score, action="ALLOW_TRADING" if approved else "PAUSE_OR_REVIEW", reason="Broker truth reconciled." if approved else "Broker truth mismatch detected.", differences=diffs, metrics={"internal_positions": len(internal), "broker_positions": len(broker), "open_orders": len(order_state["open_orders"]), "partial_orders": len(order_state["partial_orders"]), "rejected_orders": len(order_state["rejected_orders"])} )
