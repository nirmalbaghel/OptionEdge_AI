from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, List, Tuple

from optionedge_ai.contracts.enums import TransactionType
from optionedge_ai.contracts.models import ExecutionPlan, OptionLeg
from optionedge_ai.pricing.position_price_utils import strategy_required_capital, strategy_unit_quantity
from .capital_config import CapitalConfig
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard, LotSizeSafetyError


@dataclass(frozen=True)
class PositionSizeEstimate:
    requested_quantity: int
    requested_lots: int
    lot_size: int
    unit_capital_per_lot: float
    required_capital: float
    max_affordable_lots: int
    max_affordable_quantity: int
    buy_premium_capital: float
    sell_margin_capital: float
    net_debit_capital: float
    leg_breakdown: list[dict]


class PositionSizer:
    """Capital-aware lot/quantity estimator for option structures.

    For long options it uses premium × quantity. For short-option legs it uses a
    conservative configurable premium multiplier unless a future broker margin
    API is injected above this layer. This keeps PAPER and LIVE disciplined even
    before exact broker SPAN margin integration is added.
    """

    def __init__(self, config: CapitalConfig):
        self.config = config

    def estimate(self, plan: ExecutionPlan, allowed_capital: float) -> PositionSizeEstimate:
        lots, lot_size = self._requested_lots(plan.legs)
        buy_cap = 0.0
        sell_margin = 0.0
        net_debit = 0.0
        leg_rows: list[dict] = []

        for leg in plan.legs:
            qty = abs(int(getattr(leg, "quantity", 0) or 0))
            price = float(getattr(leg, "price", 0.0) or 0.0)
            tx = self._tx(leg)
            premium = price * qty
            if tx == "BUY":
                buy_cap += premium
                net_debit += premium
                margin = premium
            else:
                # SELL premium is credit, but capital still needs margin. Use a
                # safe proxy to avoid paper mode pretending short options are free.
                margin = premium * max(1.0, float(self.config.short_option_margin_multiplier or 6.0))
                sell_margin += margin
                net_debit -= premium
            leg_rows.append({
                "symbol": getattr(leg, "tradingsymbol", None) or getattr(leg, "symbol_hint", ""),
                "transaction": tx,
                "quantity": qty,
                "lot_size": int(getattr(leg, "lot_size", None) or lot_size or 1),
                "price": price,
                "premium": round(premium, 2),
                "capital_impact": round(margin, 2),
            })

        # v11.28.24.1 capital hotfix: block realistic strategy risk, not gross
        # short-leg margin for a defined-risk debit spread. This prevents PAPER
        # wallet from showing configured capital after a trade while also avoiding
        # huge false blocks for spreads.
        cap = strategy_required_capital(
            plan.legs,
            strategy=getattr(plan, "strategy_name", ""),
            short_option_margin_multiplier=self.config.short_option_margin_multiplier,
        )
        required = float(cap.get("required_capital", 0.0) or 0.0)

        unit_per_lot = required / lots if lots > 0 else 0.0
        max_lots = int(allowed_capital // unit_per_lot) if unit_per_lot > 0 else 0
        max_qty = max_lots * lot_size
        # requested_quantity is the executable strategy-unit/spread quantity, not
        # total leg quantity. Total leg quantity stays in diagnostics to avoid the
        # old dashboard mismatch: requested=100, spread_qty=50, leg_qty_total=100.
        spread_qty = strategy_unit_quantity(plan.legs) or (lots * lot_size if lots and lot_size else 0)
        leg_qty_total = sum(abs(int(getattr(l, "quantity", 0) or 0)) for l in plan.legs)
        return PositionSizeEstimate(
            requested_quantity=spread_qty,
            requested_lots=lots,
            lot_size=lot_size,
            unit_capital_per_lot=round(unit_per_lot, 2),
            required_capital=round(required, 2),
            max_affordable_lots=max_lots,
            max_affordable_quantity=max_qty,
            buy_premium_capital=round(buy_cap, 2),
            sell_margin_capital=round(sell_margin, 2),
            net_debit_capital=round(net_debit, 2),
            leg_breakdown=leg_rows + [{"summary": "strategy_quantity", "spread_qty": spread_qty, "leg_qty_total": leg_qty_total}],
        )

    def resize_plan_to_lots(self, plan: ExecutionPlan, approved_lots: int) -> ExecutionPlan:
        if approved_lots <= 0:
            return plan
        lot_size = self._infer_lot_size(plan.legs)
        current_lots, _ = self._requested_lots(plan.legs)
        if current_lots <= approved_lots:
            return plan
        return DynamicLotSizeGuard.resize_plan_to_lots(plan, approved_lots, lot_size)

    def _requested_lots(self, legs: Iterable[OptionLeg]) -> Tuple[int, int]:
        legs = list(legs or [])
        lot_size = self._infer_lot_size(legs)
        quantities = [abs(int(getattr(l, "quantity", 0) or 0)) for l in legs]
        max_qty = max(quantities) if quantities else 0
        if not max_qty or not lot_size:
            return 0, lot_size
        if max_qty % lot_size != 0:
            raise LotSizeSafetyError(f"Invalid quantity {max_qty}; it is not a multiple of resolved lot size {lot_size}")
        lots = max_qty // lot_size
        return lots, lot_size

    def _infer_lot_size(self, legs: Iterable[OptionLeg]) -> int:
        legs = list(legs or [])
        sizes = [int(getattr(l, "lot_size", 0) or 0) for l in legs if int(getattr(l, "lot_size", 0) or 0) > 0]
        if not sizes:
            raise LotSizeSafetyError("Cannot size position: broker-resolved lot_size is missing on execution legs")
        if len(set(sizes)) != 1:
            raise LotSizeSafetyError(f"Cannot size mixed-lot structure: lot_sizes={sorted(set(sizes))}")
        return sizes[0]

    def _tx(self, leg: Any) -> str:
        tx = getattr(leg, "transaction", "BUY")
        return tx.value if hasattr(tx, "value") else str(tx).upper()
