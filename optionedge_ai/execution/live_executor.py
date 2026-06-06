from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from optionedge_ai.contracts.enums import TradingMode, TransactionType
from optionedge_ai.contracts.models import ExecutionPlan, SCHEMA_VERSION
from optionedge_ai.execution.order_plan_builder import BrokerOrderRequest, OrderPlanBuilder
from optionedge_ai.monitoring.circuit_breaker import CircuitBreaker
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard, LotSizeSafetyError
from optionedge_ai.execution.order_compliance_guard import LiveOrderComplianceGuard, OrderComplianceError
from optionedge_ai.institutional_proof import ExecutionRecoveryEngine


class LiveOrderSafetyError(RuntimeError):
    pass


@dataclass(frozen=True)
class LegExecutionReceipt:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    leg_symbol: str
    transaction_type: str
    quantity: int
    order_id: str
    status: str
    filled_quantity: int
    average_price: Optional[float]
    timestamp: str
    stage: str
    error: str = ""


@dataclass(frozen=True)
class LiveExecutionResult:
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    timestamp: str
    status: str
    policy: str
    receipts: List[LegExecutionReceipt] = field(default_factory=list)
    order_ids: List[str] = field(default_factory=list)
    failures: List[Dict[str, Any]] = field(default_factory=list)
    recovery_actions: List[Dict[str, Any]] = field(default_factory=list)
    circuit_breakers: Dict[str, Any] = field(default_factory=dict)


class ZerodhaLiveExecutor:
    """Broker-confirmed hedge-first multi-leg executor.

    Contract:
    - BUY hedge legs are placed first.
    - Every hedge leg must reach COMPLETE/fill confirmation before any SELL leg.
    - If a hedge leg fails, the entire structure is cancelled and no risky leg is sent.
    - If a short/risky leg partially fails after hedges, open orders are cancelled and
      recovery metadata is returned for emergency handling.
    """

    LIVE_ENV_CONFIRM = "YES_I_UNDERSTAND_THE_RISK"
    SUCCESS_STATUSES = {"COMPLETE"}
    OPEN_STATUSES = {"OPEN", "TRIGGER PENDING", "VALIDATION PENDING", "PUT ORDER REQ RECEIVED"}
    FAILED_STATUSES = {"REJECTED", "CANCELLED", "FAILED"}

    def __init__(
        self,
        kite: Any,
        allow_real_orders: bool,
        dry_run: bool = False,
        circuit_breaker: CircuitBreaker | None = None,
        fill_timeout_seconds: int = 8,
        poll_interval_seconds: float = 0.5,
        settings: Any = None,
    ):
        self.kite = kite
        self.allow_real_orders = bool(allow_real_orders)
        self.dry_run = bool(dry_run)
        self.builder = OrderPlanBuilder()
        self.breaker = circuit_breaker or CircuitBreaker()
        self.fill_timeout = int(fill_timeout_seconds)
        self.poll_interval = float(poll_interval_seconds)
        self.lot_guard = DynamicLotSizeGuard()
        self.compliance = LiveOrderComplianceGuard(settings)
        self.recovery_engine = ExecutionRecoveryEngine(kite, None)

    def place_order_plan(self, plan: ExecutionPlan) -> LiveExecutionResult:
        self._validate_live_gates(plan)
        trade_id = str(uuid4())
        snapshot_id = str(uuid4())
        orders = self._sequence_orders(self.builder.build(plan))
        compliance_decision = self.compliance.assert_plan_allowed(plan, orders)
        receipts: List[LegExecutionReceipt] = []
        failures: List[Dict[str, Any]] = []
        recovery: List[Dict[str, Any]] = []
        order_ids: List[str] = []

        if self.dry_run:
            return LiveExecutionResult(
                SCHEMA_VERSION, plan.decision_id, trade_id, snapshot_id, datetime.now().isoformat(),
                "DRY_RUN", "BROKER_CONFIRMED_HEDGE_FIRST", [],
                [f"DRY_RUN:{o.exchange}:{o.tradingsymbol}:{o.transaction_type}:{o.quantity}" for o in orders], [], [],
                {**self.breaker.summary(), "order_compliance": compliance_decision.__dict__}
            )

        hedge_orders = [o for o in orders if o.transaction_type == TransactionType.BUY.value]
        risky_orders = [o for o in orders if o.transaction_type != TransactionType.BUY.value]

        # Stage 1: hedges must fill first.
        for order in hedge_orders:
            receipt = self._place_and_confirm(order, plan, trade_id, snapshot_id, stage="HEDGE")
            receipts.append(receipt)
            if receipt.order_id:
                order_ids.append(receipt.order_id)
            if receipt.status not in self.SUCCESS_STATUSES or receipt.filled_quantity < order.quantity:
                failures.append({"stage": "HEDGE", "order": order.__dict__, "receipt": receipt.__dict__})
                self.breaker.trip("HEDGE_EXECUTION", f"Hedge leg failed or partial: {order.tradingsymbol}")
                recovery.extend(self._cancel_open_orders(order_ids))
                return LiveExecutionResult(SCHEMA_VERSION, plan.decision_id, trade_id, snapshot_id, datetime.now().isoformat(), "BLOCKED_HEDGE_FAILED", "BROKER_CONFIRMED_HEDGE_FIRST", receipts, order_ids, failures, recovery, self.breaker.summary())

        # Stage 2: risky legs only after hedges complete.
        for order in risky_orders:
            receipt = self._place_and_confirm(order, plan, trade_id, snapshot_id, stage="RISKY")
            receipts.append(receipt)
            if receipt.order_id:
                order_ids.append(receipt.order_id)
            if receipt.status not in self.SUCCESS_STATUSES or receipt.filled_quantity < order.quantity:
                failures.append({"stage": "RISKY", "order": order.__dict__, "receipt": receipt.__dict__})
                self.breaker.trip("RISKY_EXECUTION", f"Risk leg failed or partial: {order.tradingsymbol}")
                recovery.extend(self._cancel_open_orders(order_ids))
                recovery.append({"action": "ENTRY_REPAIR_REQUIRED", "reason": "Risk leg failed after hedges; do not book trade as open until broker reconciliation confirms safe state", "failed_order": order.__dict__})
                return LiveExecutionResult(SCHEMA_VERSION, plan.decision_id, trade_id, snapshot_id, datetime.now().isoformat(), "ENTRY_REPAIR_REQUIRED", "BROKER_CONFIRMED_HEDGE_FIRST", receipts, order_ids, failures, recovery, self.breaker.summary())

        return LiveExecutionResult(SCHEMA_VERSION, plan.decision_id, trade_id, snapshot_id, datetime.now().isoformat(), "PLACED_AND_CONFIRMED", "BROKER_CONFIRMED_HEDGE_FIRST", receipts, order_ids, failures, recovery, self.breaker.summary())

    def _place_and_confirm(self, o: BrokerOrderRequest, plan: ExecutionPlan, trade_id: str, snapshot_id: str, stage: str) -> LegExecutionReceipt:
        try:
            self.compliance.reserve_order(plan, o)
        except OrderComplianceError as exc:
            raise LiveOrderSafetyError(str(exc))
        try:
            order_id = self.kite.place_order(
                variety=o.variety, exchange=o.exchange, tradingsymbol=o.tradingsymbol,
                transaction_type=o.transaction_type, quantity=o.quantity, product=o.product,
                order_type=o.order_type, price=o.price, validity=o.validity, tag=o.tag,
            )
            order_id = str(order_id)
        except Exception as exc:
            return LegExecutionReceipt(SCHEMA_VERSION, plan.decision_id, trade_id, snapshot_id, o.tradingsymbol, o.transaction_type, o.quantity, "", "PLACE_FAILED", 0, None, datetime.now().isoformat(), stage, repr(exc))

        status, filled_qty, avg_price = self._wait_for_fill(order_id, expected_qty=o.quantity)
        return LegExecutionReceipt(SCHEMA_VERSION, plan.decision_id, trade_id, snapshot_id, o.tradingsymbol, o.transaction_type, o.quantity, order_id, status, filled_qty, avg_price, datetime.now().isoformat(), stage)

    def _wait_for_fill(self, order_id: str, expected_qty: int) -> tuple[str, int, Optional[float]]:
        deadline = time.time() + self.fill_timeout
        last_status = "UNKNOWN"
        last_filled = 0
        avg_price: Optional[float] = None
        while time.time() <= deadline:
            snapshot = self._find_order(order_id)
            if snapshot:
                last_status = str(snapshot.get("status", "UNKNOWN")).upper()
                try:
                    last_filled = int(float(snapshot.get("filled_quantity") or snapshot.get("quantity") if last_status == "COMPLETE" else snapshot.get("filled_quantity") or 0))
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
            time.sleep(self.poll_interval)
        return "TIMEOUT_PARTIAL" if last_filled else "TIMEOUT_UNFILLED", last_filled, avg_price

    def _find_order(self, order_id: str) -> Dict[str, Any] | None:
        try:
            for order in self.kite.orders():
                if str(order.get("order_id")) == str(order_id):
                    return order
        except Exception:
            return None
        return None

    def _sequence_orders(self, orders: List[BrokerOrderRequest]) -> List[BrokerOrderRequest]:
        return sorted(orders, key=lambda o: 0 if o.transaction_type == TransactionType.BUY.value else 1)

    def _cancel_open_orders(self, order_ids: List[str]) -> List[Dict[str, Any]]:
        actions: List[Dict[str, Any]] = []
        for oid in order_ids:
            snapshot = self._find_order(oid)
            status = str((snapshot or {}).get("status", "")).upper()
            if status in self.OPEN_STATUSES or not snapshot:
                try:
                    self.kite.cancel_order(variety="regular", order_id=oid)
                    actions.append({"action": "CANCEL", "order_id": oid, "status": "REQUESTED"})
                except Exception as exc:
                    actions.append({"action": "CANCEL", "order_id": oid, "status": "FAILED", "error": repr(exc)})
        return actions

    def _validate_live_gates(self, plan: ExecutionPlan) -> None:
        if plan.mode not in {TradingMode.RESTRICTED, TradingMode.LIVE}:
            raise LiveOrderSafetyError(f"Mode {plan.mode.value}; live executor refused")
        if not self.allow_real_orders:
            raise LiveOrderSafetyError("execution.allow_real_orders=false")
        if os.getenv("OPTIONEDGE_ALLOW_LIVE_ORDERS") != self.LIVE_ENV_CONFIRM:
            raise LiveOrderSafetyError("OPTIONEDGE_ALLOW_LIVE_ORDERS confirmation missing")
        if self.kite is None:
            raise LiveOrderSafetyError("Kite client is unavailable")
        if not plan.legs:
            raise LiveOrderSafetyError("Execution plan has no legs")
        if not plan.decision_id:
            raise LiveOrderSafetyError("Execution plan missing decision_id")
        try:
            self.lot_guard.assert_plan_valid(plan)
        except LotSizeSafetyError as exc:
            raise LiveOrderSafetyError(str(exc))
        for leg in plan.legs:
            if not leg.tradingsymbol:
                raise LiveOrderSafetyError(f"Unresolved tradingsymbol for {leg.symbol_hint}")
            if leg.price is None or leg.price <= 0:
                raise LiveOrderSafetyError(f"Invalid limit reference price for {leg.symbol_hint}")
