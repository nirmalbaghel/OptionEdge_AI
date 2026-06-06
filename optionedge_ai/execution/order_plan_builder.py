from __future__ import annotations
from dataclasses import dataclass
from typing import List
from optionedge_ai.contracts.enums import OrderType, TransactionType
from optionedge_ai.contracts.models import ExecutionPlan, OptionLeg
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard

@dataclass(frozen=True)
class BrokerOrderRequest:
    variety: str
    exchange: str
    tradingsymbol: str
    transaction_type: str
    quantity: int
    product: str
    order_type: str
    price: float | None
    validity: str = "DAY"
    tag: str = "OptionEdgeAI"

class OrderPlanBuilder:
    """Builds validated broker-order requests from a resolved ExecutionPlan."""
    def __init__(self, variety: str = "regular", validity: str = "DAY"):
        self.variety = variety; self.validity = validity
        self.lot_guard = DynamicLotSizeGuard()

    def build(self, plan: ExecutionPlan) -> List[BrokerOrderRequest]:
        self.lot_guard.assert_plan_valid(plan)
        orders: List[BrokerOrderRequest] = []
        for leg in plan.legs:
            if not leg.tradingsymbol:
                raise ValueError(f"Unresolved leg cannot be executed: {leg.symbol_hint}")
            order_type = plan.order_type.value
            price = leg.price
            if plan.order_type == OrderType.LIMIT and (price is None or price <= 0):
                raise ValueError(f"LIMIT order requires positive price for {leg.symbol_hint}")
            orders.append(BrokerOrderRequest(
                variety=self.variety, exchange=leg.exchange, tradingsymbol=leg.tradingsymbol,
                transaction_type=leg.transaction.value, quantity=int(leg.quantity), product=plan.product,
                order_type=order_type, price=price if order_type == "LIMIT" else None,
                validity=self.validity, tag=f"OEAI-{(plan.decision_id or plan.strategy_name)[:18]}"
            ))
        return orders
