from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from optionedge_ai.broker_truth.broker_position_reconciler import BrokerPositionReconciler
from optionedge_ai.contracts.enums import TradingMode, TransactionType
from optionedge_ai.contracts.models import ExecutionPlan, SCHEMA_VERSION
from optionedge_ai.execution.order_plan_builder import BrokerOrderRequest, OrderPlanBuilder


BROKER_POSITIONS_UNAVAILABLE = "BROKER_POSITIONS_UNAVAILABLE"
BROKER_ORDERS_UNAVAILABLE = "BROKER_ORDERS_UNAVAILABLE"
BROKER_TRADES_UNAVAILABLE = "BROKER_TRADES_UNAVAILABLE"
BROKER_INTERNAL_POSITION_MISMATCH = "BROKER_INTERNAL_POSITION_MISMATCH"
ORPHAN_BROKER_POSITION = "ORPHAN_BROKER_POSITION"
INTERNAL_POSITION_MISSING_AT_BROKER = "INTERNAL_POSITION_MISSING_AT_BROKER"
BROKER_QTY_MISMATCH = "BROKER_QTY_MISMATCH"
LIVE_DRY_RUN_ORDER_PREVIEW_FAILED = "LIVE_DRY_RUN_ORDER_PREVIEW_FAILED"
LIVE_DRY_RUN_PROTECTION_PLAN_MISSING = "LIVE_DRY_RUN_PROTECTION_PLAN_MISSING"
KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"
DATA_TRUTH_UNSAFE = "DATA_TRUTH_UNSAFE"
CAPITAL_TRUTH_UNSAFE = "CAPITAL_TRUTH_UNSAFE"


@dataclass(frozen=True)
class BrokerInternalPositionDiff:
    status: str
    exchange: str
    product: str
    tradingsymbol: str
    internal_qty: int = 0
    broker_qty: int = 0
    severity: str = "INFO"
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RestrictedLiveOrderPreviewEvent:
    timestamp: str
    decision_id: str
    strategy: str
    symbol: str
    state: str
    reason: str
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RestrictedLiveDryRunReport:
    schema_version: str
    timestamp: str
    decision_id: str
    strategy: str
    symbol: str
    status: str
    approved: bool
    block_codes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    broker_truth_status: str = "UNKNOWN"
    reconciliation_status: str = "UNKNOWN"
    broker_internal_diffs: List[BrokerInternalPositionDiff] = field(default_factory=list)
    order_preview: List[Dict[str, Any]] = field(default_factory=list)
    order_count: int = 0
    protection_plan_status: str = "UNKNOWN"
    state_events: List[RestrictedLiveOrderPreviewEvent] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["broker_internal_diffs"] = [d.to_dict() for d in self.broker_internal_diffs]
        out["state_events"] = [e.to_dict() for e in self.state_events]
        return out


class RestrictedLiveOrderPreviewStateMachine:
    STATES = {
        "LIVE_DRY_RUN_REQUESTED",
        "BROKER_TRUTH_CHECKED",
        "ORDER_PREVIEW_BUILT",
        "PROTECTION_PREVIEW_BUILT",
        "LIVE_DRY_RUN_APPROVED",
        "LIVE_DRY_RUN_BLOCKED",
        "LIVE_DRY_RUN_ERROR",
    }
    ALLOWED = {
        "START": {"LIVE_DRY_RUN_REQUESTED"},
        "LIVE_DRY_RUN_REQUESTED": {"BROKER_TRUTH_CHECKED", "LIVE_DRY_RUN_BLOCKED", "LIVE_DRY_RUN_ERROR"},
        "BROKER_TRUTH_CHECKED": {"ORDER_PREVIEW_BUILT", "LIVE_DRY_RUN_BLOCKED", "LIVE_DRY_RUN_ERROR"},
        "ORDER_PREVIEW_BUILT": {"PROTECTION_PREVIEW_BUILT", "LIVE_DRY_RUN_BLOCKED", "LIVE_DRY_RUN_ERROR"},
        "PROTECTION_PREVIEW_BUILT": {"LIVE_DRY_RUN_APPROVED", "LIVE_DRY_RUN_BLOCKED", "LIVE_DRY_RUN_ERROR"},
        "LIVE_DRY_RUN_APPROVED": set(),
        "LIVE_DRY_RUN_BLOCKED": set(),
        "LIVE_DRY_RUN_ERROR": set(),
    }

    def __init__(self, decision_id: str, strategy: str, symbol: str):
        self.decision_id = decision_id
        self.strategy = strategy
        self.symbol = symbol
        self.state = "START"
        self.events: List[RestrictedLiveOrderPreviewEvent] = []

    def transition(self, target: str, reason: str, evidence: Optional[Dict[str, Any]] = None) -> None:
        target = str(target or "").upper()
        if target not in self.STATES:
            self._record("LIVE_DRY_RUN_ERROR", f"INVALID_STATE_{target}", evidence or {})
            raise ValueError(f"Invalid restricted live dry-run state: {target}")
        if target not in self.ALLOWED.get(self.state, set()):
            self._record("LIVE_DRY_RUN_ERROR", f"INVALID_TRANSITION_{self.state}_TO_{target}", evidence or {})
            raise ValueError(f"Invalid restricted live dry-run transition: {self.state} -> {target}")
        self._record(target, reason, evidence or {})
        self.state = target

    def _record(self, state: str, reason: str, evidence: Dict[str, Any]) -> None:
        self.events.append(RestrictedLiveOrderPreviewEvent(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            decision_id=self.decision_id,
            strategy=self.strategy,
            symbol=self.symbol,
            state=state,
            reason=reason,
            evidence=evidence,
        ))


def _safe_call(obj: Any, name: str) -> Tuple[bool, List[Dict[str, Any]], str]:
    try:
        fn = getattr(obj, name)
    except Exception:
        return False, [], f"missing method {name}"
    try:
        value = fn()
        if value is None:
            return True, [], ""
        if isinstance(value, dict):
            # Zerodha positions() often returns {"net": [...], "day": [...]}
            if "net" in value:
                return True, list(value.get("net") or []), ""
            return True, [value], ""
        return True, list(value or []), ""
    except Exception as exc:
        return False, [], repr(exc)


def _key(row: Dict[str, Any]) -> Tuple[str, str, str]:
    exchange = str(row.get("exchange") or "NFO").upper()
    product = str(row.get("product") or "MIS").upper()
    symbol = str(row.get("tradingsymbol") or row.get("symbol") or row.get("instrument") or "").upper()
    if ":" in symbol:
        symbol = symbol.split(":", 1)[1]
    return exchange, product, symbol


class RestrictedLiveDryRunReadiness:
    """Fail-closed restricted-LIVE dry-run gate.

    This class never calls broker.place_order. It only reads broker truth, builds
    a broker-style order preview from an already approved executable spread
    plan, verifies a protection preview, and returns an auditable report for the
    dashboard/reporting layer.
    """

    def __init__(self, settings: Any = None, order_builder: Optional[OrderPlanBuilder] = None):
        self.settings = settings
        self.order_builder = order_builder or OrderPlanBuilder()
        self.pos_reconciler = BrokerPositionReconciler()

    def evaluate(
        self,
        *,
        plan: ExecutionPlan,
        broker: Any,
        internal_positions: Optional[Iterable[Dict[str, Any]]] = None,
        data_truth_safe: bool = True,
        capital_truth_safe: bool = True,
        kill_switch_decision: Any = None,
    ) -> RestrictedLiveDryRunReport:
        state = RestrictedLiveOrderPreviewStateMachine(plan.decision_id, plan.strategy_name, plan.instrument)
        block_codes: List[str] = []
        warnings: List[str] = []
        metadata: Dict[str, Any] = {"real_order_placement_called": False, "mode": getattr(plan.mode, "value", str(plan.mode))}
        diffs: List[BrokerInternalPositionDiff] = []
        order_preview: List[Dict[str, Any]] = []
        protection_status = "UNKNOWN"

        try:
            state.transition("LIVE_DRY_RUN_REQUESTED", "Restricted LIVE dry-run requested", {"decision_id": plan.decision_id})
        except ValueError:
            pass

        if self._kill_active(kill_switch_decision):
            block_codes.append(KILL_SWITCH_ACTIVE)
        if not data_truth_safe:
            block_codes.append(DATA_TRUTH_UNSAFE)
        if not capital_truth_safe:
            block_codes.append(CAPITAL_TRUTH_UNSAFE)

        pos_ok, broker_positions, pos_err = _safe_call(broker, "positions")
        orders_ok, broker_orders, ord_err = _safe_call(broker, "orders")
        trades_ok, broker_trades, trd_err = _safe_call(broker, "trades")
        metadata.update({
            "broker_position_count": len(broker_positions),
            "broker_order_count": len(broker_orders),
            "broker_trade_count": len(broker_trades),
            "broker_errors": {"positions": pos_err, "orders": ord_err, "trades": trd_err},
        })
        if not pos_ok:
            block_codes.append(BROKER_POSITIONS_UNAVAILABLE)
        if not orders_ok:
            block_codes.append(BROKER_ORDERS_UNAVAILABLE)
        if not trades_ok:
            block_codes.append(BROKER_TRADES_UNAVAILABLE)

        if pos_ok:
            diffs = self._reconcile_positions(internal_positions or [], broker_positions)
            for diff in diffs:
                if diff.status == "BROKER_ONLY":
                    block_codes.append(ORPHAN_BROKER_POSITION)
                elif diff.status == "INTERNAL_ONLY":
                    block_codes.append(INTERNAL_POSITION_MISSING_AT_BROKER)
                elif diff.status == "QUANTITY_MISMATCH":
                    block_codes.extend([BROKER_INTERNAL_POSITION_MISMATCH, BROKER_QTY_MISMATCH])
                elif diff.status in {"SYMBOL_MISMATCH", "SIDE_MISMATCH", "UNKNOWN_BROKER_STATE"}:
                    block_codes.append(BROKER_INTERNAL_POSITION_MISMATCH)

        try:
            state.transition("BROKER_TRUTH_CHECKED", "Broker truth fetched and reconciled", {"block_codes": list(dict.fromkeys(block_codes)), "diffs": [d.to_dict() for d in diffs]})
        except ValueError:
            pass

        try:
            orders = self.order_builder.build(plan)
            self._validate_order_preview(orders)
            order_preview = [self._order_to_preview(o) for o in orders]
            state.transition("ORDER_PREVIEW_BUILT", "Broker-style order preview built without calling place_order", {"order_count": len(order_preview)})
        except Exception as exc:
            block_codes.append(LIVE_DRY_RUN_ORDER_PREVIEW_FAILED)
            metadata["order_preview_error"] = repr(exc)

        protection_ok, protection_reason = self._protection_preview_available(plan)
        protection_status = "READY" if protection_ok else "MISSING"
        if not protection_ok:
            block_codes.append(LIVE_DRY_RUN_PROTECTION_PLAN_MISSING)
        try:
            if order_preview:
                state.transition("PROTECTION_PREVIEW_BUILT", protection_reason, {"protection_plan_status": protection_status})
        except ValueError:
            pass

        block_codes = list(dict.fromkeys(block_codes))
        approved = not block_codes
        final_state = "LIVE_DRY_RUN_APPROVED" if approved else "LIVE_DRY_RUN_BLOCKED"
        try:
            state.transition(final_state, "Restricted LIVE dry-run approved" if approved else "Restricted LIVE dry-run blocked", {"block_codes": block_codes})
        except ValueError:
            pass

        return RestrictedLiveDryRunReport(
            schema_version=SCHEMA_VERSION,
            timestamp=datetime.now().isoformat(timespec="seconds"),
            decision_id=plan.decision_id,
            strategy=plan.strategy_name,
            symbol=plan.instrument,
            status="APPROVED" if approved else "BLOCKED",
            approved=approved,
            block_codes=block_codes,
            warnings=warnings,
            broker_truth_status="SAFE" if pos_ok and orders_ok and trades_ok else "UNAVAILABLE",
            reconciliation_status="MATCHED" if not diffs else "MISMATCH",
            broker_internal_diffs=diffs,
            order_preview=order_preview,
            order_count=len(order_preview),
            protection_plan_status=protection_status,
            state_events=state.events,
            metadata=metadata,
        )

    def _kill_active(self, decision: Any) -> bool:
        if decision is None:
            return False
        if isinstance(decision, dict):
            return bool(decision.get("kill_active") or not decision.get("approved", True))
        return bool(getattr(decision, "kill_active", False) or not getattr(decision, "approved", True))

    def _reconcile_positions(self, internal_positions: Iterable[Dict[str, Any]], broker_positions: Iterable[Dict[str, Any]]) -> List[BrokerInternalPositionDiff]:
        internal = self.pos_reconciler.aggregate(internal_positions or [])
        broker = self.pos_reconciler.aggregate(broker_positions or [])
        diffs: List[BrokerInternalPositionDiff] = []
        all_keys = sorted(set(internal) | set(broker))
        for exchange, product, symbol in all_keys:
            i_qty = int((internal.get((exchange, product, symbol)) or {}).get("quantity") or 0)
            b_qty = int((broker.get((exchange, product, symbol)) or {}).get("quantity") or 0)
            if i_qty == b_qty:
                continue
            if i_qty and not b_qty:
                status = "INTERNAL_ONLY"
                reason = "Internal position is missing at broker."
            elif b_qty and not i_qty:
                status = "BROKER_ONLY"
                reason = "Broker has orphan position missing internally."
            else:
                status = "QUANTITY_MISMATCH"
                reason = "Internal and broker quantities differ."
            diffs.append(BrokerInternalPositionDiff(status, exchange, product, symbol, i_qty, b_qty, "CRITICAL", reason))
        return diffs

    def _validate_order_preview(self, orders: Sequence[BrokerOrderRequest]) -> None:
        if not orders:
            raise ValueError("No orders generated for live dry-run preview")
        for idx, order in enumerate(orders, 1):
            if not order.tradingsymbol:
                raise ValueError(f"LEG_{idx}_TRADINGSYMBOL_MISSING")
            if str(order.exchange or "").upper() != "NFO":
                raise ValueError(f"LEG_{idx}_EXCHANGE_INVALID")
            if str(order.transaction_type or "").upper() not in {"BUY", "SELL"}:
                raise ValueError(f"LEG_{idx}_TRANSACTION_INVALID")
            if int(order.quantity or 0) <= 0:
                raise ValueError(f"LEG_{idx}_QUANTITY_INVALID")
            if str(order.product or "").upper() not in {"MIS", "NRML"}:
                raise ValueError(f"LEG_{idx}_PRODUCT_INVALID")
            if str(order.order_type or "").upper() not in {"MARKET", "LIMIT", "SL", "SL-M"}:
                raise ValueError(f"LEG_{idx}_ORDER_TYPE_INVALID")
            if not str(order.tag or "").startswith("OEAI-"):
                raise ValueError(f"LEG_{idx}_ORDER_TAG_INVALID")

    def _order_to_preview(self, order: BrokerOrderRequest) -> Dict[str, Any]:
        return {
            "variety": order.variety,
            "exchange": order.exchange,
            "tradingsymbol": order.tradingsymbol,
            "transaction_type": order.transaction_type,
            "quantity": int(order.quantity),
            "product": order.product,
            "order_type": order.order_type,
            "price": order.price,
            "validity": order.validity,
            "tag": order.tag,
            "real_order_placement": "NOT_CALLED_RESTRICTED_DRY_RUN",
        }

    def _protection_preview_available(self, plan: ExecutionPlan) -> Tuple[bool, str]:
        stop_rules = list(getattr(plan.exit_plan, "stop_rules", []) or [])
        target_rules = list(getattr(plan.exit_plan, "target_rules", []) or [])
        entry = plan.entry
        has_sl = bool(stop_rules) or getattr(entry, "stop_loss", None) not in (None, 0, 0.0)
        has_target = bool(target_rules) or getattr(entry, "target", None) not in (None, 0, 0.0)
        if not has_sl or not has_target:
            return False, "LIVE dry-run protection preview missing SL/target plan"
        return True, "LIVE dry-run protection preview built from exit_plan/entry SL-target"
