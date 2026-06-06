from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Dict, List
from uuid import uuid4


@dataclass(frozen=True)
class OrderHealthReport:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    timestamp: str
    approved: bool
    stale_orders: List[Dict[str, Any]] = field(default_factory=list)
    rejected_orders: List[Dict[str, Any]] = field(default_factory=list)
    open_orders: List[Dict[str, Any]] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)


class OrderSupervisor:
    """Monitors broker order state and detects stale/rejected/open orders."""

    SCHEMA_VERSION = "5.0.0"

    def __init__(self, broker: Any, max_open_age_seconds: int = 30):
        self.broker = broker
        self.max_age = int(max_open_age_seconds)

    def evaluate(self, decision_id: str = "", trade_id: str = "") -> OrderHealthReport:
        now = datetime.now()
        open_orders: List[Dict[str, Any]] = []
        stale: List[Dict[str, Any]] = []
        rejected: List[Dict[str, Any]] = []
        reasons: List[str] = []
        for order in self._orders():
            status = str(order.get("status", "")).upper()
            if status in {"REJECTED", "CANCELLED", "FAILED"}:
                rejected.append(order)
            if status in {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}:
                open_orders.append(order)
                if self._is_stale(order, now):
                    stale.append(order)
        if stale:
            reasons.append(f"{len(stale)} stale broker orders detected")
        if rejected:
            reasons.append(f"{len(rejected)} rejected/cancelled/failed orders detected")
        approved = not stale
        return OrderHealthReport(self.SCHEMA_VERSION, decision_id, trade_id, str(uuid4()), now.isoformat(), approved, stale, rejected, open_orders, reasons)

    def cancel_open_orders(self) -> List[Dict[str, Any]]:
        results: List[Dict[str, Any]] = []
        for order in self._orders():
            status = str(order.get("status", "")).upper()
            oid = str(order.get("order_id") or "")
            variety = str(order.get("variety") or "regular")
            if oid and status in {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}:
                try:
                    self.broker.cancel_order(variety=variety, order_id=oid)
                    results.append({"order_id": oid, "status": "CANCELLED"})
                except Exception as exc:
                    results.append({"order_id": oid, "status": "FAILED", "error": repr(exc)})
        return results

    def _orders(self) -> List[Dict[str, Any]]:
        try:
            return list(self.broker.orders())
        except Exception:
            return []

    def _is_stale(self, order: Dict[str, Any], now: datetime) -> bool:
        ts = order.get("order_timestamp") or order.get("exchange_timestamp") or order.get("created_at")
        if not ts:
            return False
        try:
            if isinstance(ts, datetime):
                t = ts
            else:
                t = datetime.fromisoformat(str(ts).replace("Z", "+00:00")).replace(tzinfo=None)
            return now - t > timedelta(seconds=self.max_age)
        except Exception:
            return False
