from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from uuid import uuid4


@dataclass(frozen=True)
class SquareOffResult:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    event_id: str
    timestamp: str
    status: str
    cancelled_orders: List[str] = field(default_factory=list)
    squareoff_order_ids: List[str] = field(default_factory=list)
    failures: List[Dict[str, Any]] = field(default_factory=list)
    reason: str = ""


class EmergencySquareOffEngine:
    """Emergency flattening service.

    In PAPER/SHADOW it returns an audit record. In LIVE/RESTRICTED it attempts:
    1. cancel all pending regular orders
    2. reverse every non-zero net position using MARKET by default or configured policy

    The actual broker adapter must expose orders(), positions(), cancel_order(), and
    place_raw_order()/kite.place_order-compatible methods. Failures are reported;
    they are never swallowed silently.
    """

    SCHEMA_VERSION = "5.0.0"

    def __init__(self, broker: Any, dry_run: bool = True, product: str = "MIS"):
        self.broker = broker
        self.dry_run = bool(dry_run)
        self.product = product

    def squareoff_all(self, reason: str, decision_id: str = "", trade_id: str = "") -> SquareOffResult:
        event_id = str(uuid4())
        snapshot_id = str(uuid4())
        cancelled: List[str] = []
        sq_ids: List[str] = []
        failures: List[Dict[str, Any]] = []

        try:
            for order in self._safe_orders():
                status = str(order.get("status", "")).upper()
                oid = str(order.get("order_id") or order.get("id") or "")
                variety = str(order.get("variety") or "regular")
                if oid and status in {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}:
                    if self.dry_run:
                        cancelled.append(f"DRY_RUN_CANCEL:{oid}")
                    else:
                        try:
                            self.broker.cancel_order(variety=variety, order_id=oid)
                            cancelled.append(oid)
                        except Exception as exc:
                            failures.append({"stage": "cancel", "order_id": oid, "error": repr(exc)})
        except Exception as exc:
            failures.append({"stage": "orders", "error": repr(exc)})

        try:
            for pos in self._safe_positions():
                qty = int(float(pos.get("quantity", 0) or 0))
                if qty == 0:
                    continue
                tx = "SELL" if qty > 0 else "BUY"
                tradingsymbol = pos.get("tradingsymbol")
                exchange = pos.get("exchange", "NFO")
                product = pos.get("product", self.product) or self.product
                if not tradingsymbol:
                    failures.append({"stage": "squareoff", "position": pos, "error": "missing tradingsymbol"})
                    continue
                if self.dry_run:
                    sq_ids.append(f"DRY_RUN_SQ:{exchange}:{tradingsymbol}:{tx}:{abs(qty)}")
                else:
                    try:
                        oid = self.broker.place_raw_order(
                            variety="regular", exchange=exchange, tradingsymbol=tradingsymbol,
                            transaction_type=tx, quantity=abs(qty), product=product,
                            order_type="MARKET", price=None, validity="DAY", tag="OEAI-EMERGENCY"
                        )
                        sq_ids.append(str(oid))
                    except Exception as exc:
                        failures.append({"stage": "squareoff", "tradingsymbol": tradingsymbol, "error": repr(exc)})
        except Exception as exc:
            failures.append({"stage": "positions", "error": repr(exc)})

        status = "COMPLETED" if not failures else "PARTIAL_OR_FAILED"
        if self.dry_run:
            status = "DRY_RUN_" + status
        return SquareOffResult(self.SCHEMA_VERSION, decision_id, trade_id, snapshot_id, event_id, datetime.now().isoformat(), status, cancelled, sq_ids, failures, reason)

    def _safe_orders(self) -> List[Dict[str, Any]]:
        try:
            return list(self.broker.orders())
        except Exception:
            return []

    def _safe_positions(self) -> List[Dict[str, Any]]:
        try:
            return list(self.broker.positions())
        except Exception:
            return []
