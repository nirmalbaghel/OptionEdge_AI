from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class RecoveryPolicy:
    max_retries: int = 2
    retry_order_type: str = "MARKET"
    retry_price_slippage_pct: float = 0.75
    enable_emergency_squareoff: bool = True
    fail_closed_on_unconfirmed: bool = True
    cancel_open_orders_before_retry: bool = True
    allow_manual_approval_fallback: bool = True


@dataclass(frozen=True)
class RecoveryResult:
    timestamp: str
    status: str
    actions: List[Dict[str, Any]] = field(default_factory=list)
    unresolved_legs: List[Dict[str, Any]] = field(default_factory=list)
    message: str = ""
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ExecutionRecoveryEngine:
    """Desk-grade partial-fill and failed-leg repair engine.

    It cancels stale open orders first, detects naked exposure, retries exact
    unfilled leg quantities, escalates limit-to-market repair policy, and returns
    EMERGENCY_REQUIRED instead of silently treating an unconfirmed leg as closed.
    """

    SUCCESS = {"COMPLETE", "FILLED", "EXECUTED"}
    OPEN = {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED", "AMO REQ RECEIVED", "MODIFY VALIDATION PENDING"}

    def __init__(self, broker: Any, settings: Any = None):
        self.broker = broker
        self.settings = settings
        self.policy = RecoveryPolicy(
            max_retries=int(self._get("execution_recovery.max_retries", 2)),
            retry_order_type=str(self._get("execution_recovery.retry_order_type", "MARKET")),
            retry_price_slippage_pct=float(self._get("execution_recovery.retry_price_slippage_pct", 0.75)),
            enable_emergency_squareoff=bool(self._get("execution_recovery.enable_emergency_squareoff", True)),
            fail_closed_on_unconfirmed=bool(self._get("execution_recovery.fail_closed_on_unconfirmed", True)),
            cancel_open_orders_before_retry=bool(self._get("execution_recovery.cancel_open_orders_before_retry", True)),
            allow_manual_approval_fallback=bool(self._get("execution_recovery.allow_manual_approval_fallback", True)),
        )

    def recover_failed_exit_legs(self, close_plan: List[Dict[str, Any]], receipts: List[Dict[str, Any]], failures: List[Dict[str, Any]], product: str = "MIS") -> RecoveryResult:
        actions: List[Dict[str, Any]] = []
        unresolved: List[Dict[str, Any]] = []
        diagnostics: Dict[str, Any] = {"cancelled_open_orders": [], "naked_exposure": [], "repair_policy": asdict(self.policy)}
        if self.policy.cancel_open_orders_before_retry:
            diagnostics["cancelled_open_orders"] = self._cancel_open_orders_for_plan(close_plan)
            actions.extend({"action": "CANCEL_STALE_ORDER", **x} for x in diagnostics["cancelled_open_orders"])
        naked = self._detect_naked_exposure(close_plan, receipts)
        diagnostics["naked_exposure"] = naked
        receipt_by_leg = {str(r.get("leg_id")): r for r in receipts}
        failure_leg_ids = {str(f.get("leg_id")) for f in failures if f.get("leg_id")}
        for row in close_plan:
            leg_id = str(row.get("leg_id"))
            receipt = receipt_by_leg.get(leg_id, {})
            required = int(row.get("close_quantity") or row.get("quantity") or 0)
            filled = int(receipt.get("filled_quantity") or 0)
            status = str(receipt.get("status") or "").upper()
            remaining = max(0, required - filled)
            if remaining <= 0 and status in self.SUCCESS and leg_id not in failure_leg_ids:
                continue
            repair_qty = remaining or required
            retry_actions = self._retry_leg(row, repair_qty, product)
            actions.extend(retry_actions)
            if not retry_actions or retry_actions[-1].get("status") not in self.SUCCESS or int(retry_actions[-1].get("filled_quantity") or 0) < repair_qty:
                unresolved.append({**row, "remaining_quantity": repair_qty, "last_retry": retry_actions[-1] if retry_actions else None, "manual_action": "BROKER_SQUARE_OFF_REQUIRED"})
        if unresolved:
            status = "EMERGENCY_REQUIRED" if self.policy.enable_emergency_squareoff or naked else "REPAIR_REQUIRED"
            if self.policy.allow_manual_approval_fallback:
                actions.append({"action": "MANUAL_APPROVAL_FALLBACK", "status": "REQUIRED", "reason": "Unresolved leg exposure after retry budget"})
            msg = "Unresolved leg exposure remains; trading must stay paused and broker/manual square-off is required."
        elif actions:
            status = "REPAIRED_CONFIRMED"
            msg = "All failed/partial leg exits repaired and confirmed."
        else:
            status = "NO_RECOVERY_NEEDED"
            msg = "No repairable failure found."
        return RecoveryResult(datetime.now().isoformat(), status, actions, unresolved, msg, diagnostics)

    def _cancel_open_orders_for_plan(self, close_plan: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        cancelled: List[Dict[str, Any]] = []
        if not self.broker or not hasattr(self.broker, "orders") or not hasattr(self.broker, "cancel_order"):
            return cancelled
        symbols = {str(r.get("tradingsymbol")) for r in close_plan if r.get("tradingsymbol")}
        try:
            for order in self.broker.orders() or []:
                if str(order.get("tradingsymbol")) not in symbols:
                    continue
                if str(order.get("status") or "").upper() not in self.OPEN:
                    continue
                oid = str(order.get("order_id") or "")
                variety = str(order.get("variety") or "regular")
                try:
                    res = self.broker.cancel_order(variety, oid)
                    cancelled.append({"order_id": oid, "tradingsymbol": order.get("tradingsymbol"), "status": "CANCEL_SENT", "result": str(res)})
                except Exception as exc:
                    cancelled.append({"order_id": oid, "tradingsymbol": order.get("tradingsymbol"), "status": "CANCEL_FAILED", "error": repr(exc)})
        except Exception as exc:
            cancelled.append({"status": "ORDERS_READ_FAILED", "error": repr(exc)})
        return cancelled

    def _detect_naked_exposure(self, close_plan: List[Dict[str, Any]], receipts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        receipt_by_leg = {str(r.get("leg_id")): r for r in receipts}
        exposures = []
        by_underlying: Dict[str, List[Dict[str, Any]]] = {}
        for row in close_plan:
            u = str(row.get("underlying") or row.get("instrument") or row.get("tradingsymbol") or "UNKNOWN").split("26")[0]
            by_underlying.setdefault(u, []).append(row)
        for u, rows in by_underlying.items():
            filled_buy_closes = 0; filled_sell_closes = 0
            for row in rows:
                r = receipt_by_leg.get(str(row.get("leg_id")), {})
                filled = int(r.get("filled_quantity") or 0)
                close_tx = str(row.get("close_transaction") or "").upper()
                if close_tx == "BUY": filled_buy_closes += filled
                elif close_tx == "SELL": filled_sell_closes += filled
            if filled_buy_closes != filled_sell_closes and (filled_buy_closes or filled_sell_closes):
                exposures.append({"underlying": u, "filled_buy_closes": filled_buy_closes, "filled_sell_closes": filled_sell_closes, "status": "POTENTIAL_NAKED_OR_UNHEDGED_EXPOSURE"})
        return exposures

    def _retry_leg(self, row: Dict[str, Any], quantity: int, product: str) -> List[Dict[str, Any]]:
        actions: List[Dict[str, Any]] = []
        if quantity <= 0 or not self.broker:
            return actions
        order_types = [self.policy.retry_order_type]
        if self.policy.retry_order_type.upper() != "MARKET":
            order_types.append("MARKET")
        for attempt in range(1, self.policy.max_retries + 1):
            order_type = order_types[min(attempt - 1, len(order_types) - 1)]
            try:
                oid = self.broker.place_raw_order(variety="regular", exchange=row.get("exchange") or "NFO", tradingsymbol=row.get("tradingsymbol"), transaction_type=row.get("close_transaction"), quantity=int(quantity), product=product, order_type=order_type, price=row.get("retry_price") if order_type != "MARKET" else None, validity="DAY", tag=f"OEAI-REPAIR-{attempt}")
                status, filled, avg = self._confirm(str(oid), int(quantity))
                actions.append({"action": "RETRY_CLOSE_LEG", "attempt": attempt, "order_type": order_type, "order_id": str(oid), "leg_id": row.get("leg_id"), "tradingsymbol": row.get("tradingsymbol"), "quantity": quantity, "status": status, "filled_quantity": filled, "average_price": avg})
                if status in self.SUCCESS and int(filled) >= int(quantity):
                    return actions
            except Exception as exc:
                actions.append({"action": "RETRY_CLOSE_LEG", "attempt": attempt, "order_type": order_type, "leg_id": row.get("leg_id"), "tradingsymbol": row.get("tradingsymbol"), "quantity": quantity, "status": "PLACE_FAILED", "error": repr(exc)})
        return actions

    def _confirm(self, order_id: str, expected_qty: int) -> tuple[str, int, Optional[float]]:
        try:
            orders = self.broker.orders() if hasattr(self.broker, "orders") else []
            for order in orders or []:
                if str(order.get("order_id")) == str(order_id):
                    status = str(order.get("status") or "UNKNOWN").upper()
                    filled = int(float(order.get("filled_quantity") or (order.get("quantity") if status in self.SUCCESS else 0) or 0))
                    avg = float(order.get("average_price") or 0) or None
                    return status, filled, avg
        except Exception:
            pass
        return "UNCONFIRMED", 0, None

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
