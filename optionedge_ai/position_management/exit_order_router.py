from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Optional, Tuple

from optionedge_ai.contracts.enums import TradingMode, TransactionType
from optionedge_ai.contracts.models import SCHEMA_VERSION
from optionedge_ai.execution.order_compliance_guard import LiveOrderComplianceGuard
from optionedge_ai.execution.order_plan_builder import BrokerOrderRequest
from optionedge_ai.institutional_proof import ExecutionRecoveryEngine
from .models import ExitAction, ManagedPosition, to_record


@dataclass(frozen=True)
class ExitOrderResult:
    schema_version: str
    timestamp: str
    trade_id: str
    decision_id: str
    mode: str
    status: str
    action_id: str
    exit_quantity: int
    reason: str
    broker_order_ids: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)


class ExitOrderRouter:
    """Routes partial/full exit actions to PAPER, SHADOW, RESTRICTED or LIVE.

    Safety contract for multi-leg strategies:
    - action.exit_quantity is the strategy-unit quantity to close PER LEG.
    - A two-leg 30-qty BANKNIFTY spread therefore sends 30 close quantity on
      each leg, not one shared 30-qty bucket across the whole structure.
    - LIVE exits are not considered booked until broker order status confirms
      all leg-close orders as COMPLETE for the requested per-leg quantity.
    """

    SUCCESS_STATUSES = {"COMPLETE", "FILLED", "EXECUTED"}
    FAILED_STATUSES = {"REJECTED", "CANCELLED", "FAILED"}
    OPEN_STATUSES = {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}

    def __init__(self, broker: Any, settings: Any):
        self.broker = broker
        self.settings = settings
        self.allow_real_orders = bool(settings.get("execution.allow_real_orders", False)) if settings else False
        self.dry_run_live_orders = bool(settings.get("execution.dry_run_live_orders", True)) if settings else True
        self.product = str(settings.get("instruments.product", "MIS")) if settings else "MIS"
        self.order_type = str(settings.get("partial_exit.exit_order_type", "LIMIT")) if settings else "LIMIT"
        self.fill_timeout_seconds = int(settings.get("partial_exit.exit_fill_timeout_seconds", 8)) if settings else 8
        self.poll_interval_seconds = float(settings.get("partial_exit.exit_poll_interval_seconds", 0.5)) if settings else 0.5
        self.recovery_engine = ExecutionRecoveryEngine(broker, settings)
        self.compliance = LiveOrderComplianceGuard(settings)

    def route(self, position: ManagedPosition, action: ExitAction) -> ExitOrderResult:
        mode = str(position.mode).upper()
        close_plan = self._build_leg_close_plan(position, action)
        if not close_plan:
            return ExitOrderResult(
                SCHEMA_VERSION, datetime.now().isoformat(), position.trade_id, position.decision_id,
                mode, "EXIT_REJECTED_NO_OPEN_LEGS", action.action_id, action.exit_quantity, action.reason, [],
                {"reason": "No open leg quantity available to close", "action": to_record(action)},
            )
        if mode in {TradingMode.PAPER.value, TradingMode.SHADOW.value, TradingMode.RESEARCH.value}:
            return ExitOrderResult(
                SCHEMA_VERSION, datetime.now().isoformat(), position.trade_id, position.decision_id,
                mode, "PAPER_EXIT_FILLED", action.action_id, action.exit_quantity, action.reason, [],
                {"action": to_record(action), "leg_close_plan": close_plan, "quantity_semantics": "PER_LEG_STRATEGY_UNIT"},
            )
        if mode == TradingMode.RESTRICTED.value and bool(self.settings.get("restricted_live.require_manual_confirmation", True)):
            return ExitOrderResult(
                SCHEMA_VERSION, datetime.now().isoformat(), position.trade_id, position.decision_id,
                mode, "PENDING_MANUAL_CONFIRMATION", action.action_id, action.exit_quantity, action.reason, [],
                {"manual_confirmation_required": True, "action": to_record(action), "leg_close_plan": close_plan},
            )
        if mode == TradingMode.LIVE.value and (not self.allow_real_orders or self.dry_run_live_orders):
            return ExitOrderResult(
                SCHEMA_VERSION, datetime.now().isoformat(), position.trade_id, position.decision_id,
                mode, "LIVE_EXIT_DRY_RUN", action.action_id, action.exit_quantity, action.reason,
                [f"DRY_EXIT:{row['tradingsymbol']}:{row['close_transaction']}:{row['close_quantity']}" for row in close_plan],
                {"dry_run": True, "action": to_record(action), "leg_close_plan": close_plan, "quantity_semantics": "PER_LEG_STRATEGY_UNIT"},
            )
        return self._route_live(position, action, close_plan)

    def _build_leg_close_plan(self, position: ManagedPosition, action: ExitAction) -> List[Dict[str, Any]]:
        requested = max(0, int(action.exit_quantity or 0))
        out: List[Dict[str, Any]] = []
        for leg in position.legs:
            open_qty = max(0, int(getattr(leg, "open_quantity", 0) or 0))
            if open_qty <= 0:
                continue
            qty = min(open_qty, requested or open_qty)
            if qty <= 0:
                continue
            tx = TransactionType.SELL.value if leg.transaction == TransactionType.BUY.value else TransactionType.BUY.value
            out.append({
                "leg_id": leg.leg_id,
                "tradingsymbol": leg.tradingsymbol,
                "exchange": leg.exchange,
                "original_transaction": leg.transaction,
                "close_transaction": tx,
                "open_quantity_before_exit": open_qty,
                "close_quantity": qty,
                "lot_size": getattr(leg, "lot_size", None),
                "reference_price": float(getattr(leg, "last_price", 0.0) or getattr(leg, "entry_price", 0.0) or 0.0),
            })
        return out

    def _route_live(self, position: ManagedPosition, action: ExitAction, close_plan: List[Dict[str, Any]]) -> ExitOrderResult:
        order_ids: List[str] = []
        failures: List[Dict[str, Any]] = []
        receipts: List[Dict[str, Any]] = []
        compliance_plan = SimpleNamespace(decision_id=position.decision_id)
        for row in close_plan:
            if not row.get("tradingsymbol"):
                failures.append({"leg_id": row.get("leg_id"), "reason": "tradingsymbol missing"})
                continue
            try:
                price = float(row.get("reference_price") or 0.0) if self.order_type.upper() == "LIMIT" else None
                order_request = BrokerOrderRequest(
                    variety="regular",
                    exchange=row["exchange"],
                    tradingsymbol=row["tradingsymbol"],
                    transaction_type=row["close_transaction"],
                    quantity=int(row["close_quantity"]),
                    product=self.product,
                    order_type=self.order_type.upper(),
                    price=price,
                    validity="DAY",
                    tag=f"OEAI-EXIT-{position.trade_id[:8]}",
                )
                self.compliance.reserve_order(compliance_plan, order_request)
                oid = self.broker.place_raw_order(
                    variety="regular", exchange=row["exchange"], tradingsymbol=row["tradingsymbol"],
                    transaction_type=row["close_transaction"], quantity=int(row["close_quantity"]), product=self.product,
                    order_type=order_request.order_type, price=order_request.price, validity=order_request.validity, tag=order_request.tag,
                )
                oid = str(oid)
                order_ids.append(oid)
                status, filled_qty, avg_price = self._wait_for_fill(oid, expected_qty=int(row["close_quantity"]))
                receipt = {**row, "order_id": oid, "status": status, "filled_quantity": filled_qty, "average_price": avg_price}
                receipts.append(receipt)
                if status not in self.SUCCESS_STATUSES or filled_qty < int(row["close_quantity"]):
                    failures.append({"leg_id": row.get("leg_id"), "order_id": oid, "reason": f"Exit fill not confirmed: {status} {filled_qty}/{row['close_quantity']}"})
            except Exception as exc:
                failures.append({"leg_id": row.get("leg_id"), "reason": repr(exc)})

        recovery = None
        if failures and order_ids:
            recovery = self.recovery_engine.recover_failed_exit_legs(close_plan, receipts, failures, product=self.product)
            if recovery.status == "REPAIRED_CONFIRMED":
                failures = []
        if not order_ids:
            status = "LIVE_EXIT_REJECTED"
        elif failures:
            any_filled = any(int(r.get("filled_quantity") or 0) > 0 for r in receipts)
            if recovery and recovery.status in {"EMERGENCY_REQUIRED", "REPAIR_REQUIRED"} and any_filled:
                status = "LIVE_EXIT_REPAIR_REQUIRED"
            else:
                status = "LIVE_EXIT_PARTIAL" if any_filled else "LIVE_EXIT_REJECTED"
        else:
            status = "LIVE_EXIT_FILLED_CONFIRMED"
        return ExitOrderResult(
            SCHEMA_VERSION, datetime.now().isoformat(), position.trade_id, position.decision_id,
            position.mode, status, action.action_id, action.exit_quantity, action.reason, order_ids,
            {"failures": failures, "receipts": receipts, "recovery": recovery.to_dict() if recovery else None, "action": to_record(action), "leg_close_plan": close_plan, "quantity_semantics": "PER_LEG_STRATEGY_UNIT"},
        )

    def _wait_for_fill(self, order_id: str, expected_qty: int) -> Tuple[str, int, Optional[float]]:
        deadline = time.time() + max(0, self.fill_timeout_seconds)
        last_status = "UNKNOWN"
        last_filled = 0
        avg_price: Optional[float] = None
        first_poll = True
        while first_poll or time.time() <= deadline:
            first_poll = False
            snapshot = self._find_order(order_id)
            if snapshot:
                last_status = str(snapshot.get("status", "UNKNOWN")).upper()
                try:
                    if last_status in self.SUCCESS_STATUSES and not snapshot.get("filled_quantity"):
                        last_filled = int(float(snapshot.get("quantity") or expected_qty or 0))
                    else:
                        last_filled = int(float(snapshot.get("filled_quantity") or 0))
                except Exception:
                    last_filled = 0
                try:
                    avg_price = float(snapshot.get("average_price") or 0) or None
                except Exception:
                    avg_price = None
                if last_status in self.SUCCESS_STATUSES and last_filled >= expected_qty:
                    return last_status, last_filled, avg_price
                if last_status in self.FAILED_STATUSES:
                    return last_status, last_filled, avg_price
            if self.fill_timeout_seconds <= 0:
                break
            time.sleep(self.poll_interval_seconds)
        if last_status == "UNKNOWN" and not self._broker_supports_order_polling():
            return "UNCONFIRMED_NO_ORDER_POLLING", 0, avg_price
        return ("TIMEOUT_PARTIAL" if last_filled else f"TIMEOUT_UNFILLED_{last_status}", last_filled, avg_price)

    def _find_order(self, order_id: str) -> Dict[str, Any] | None:
        try:
            orders = self.broker.orders() if hasattr(self.broker, "orders") else []
            for order in orders or []:
                if str(order.get("order_id")) == str(order_id):
                    return order
        except Exception:
            return None
        return None

    def _broker_supports_order_polling(self) -> bool:
        return self.broker is not None and hasattr(self.broker, "orders")
