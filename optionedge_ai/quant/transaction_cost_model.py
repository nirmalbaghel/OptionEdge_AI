from __future__ import annotations

from typing import Any, Dict, List

from optionedge_ai.contracts.models import OptionLeg
from optionedge_ai.costs.charges import IndianOptionsChargesModel
from optionedge_ai.quant.models import TransactionCostEstimate


class TransactionCostModel:
    """Cost model for EV/POP decisions: charges + bid/ask + slippage + impact."""

    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings
        self.charges_model = IndianOptionsChargesModel()
        self.default_slippage_pct = float(self._get("quant_scenario.slippage_pct", self._get("risk_reward.slippage_pct", 0.15)))
        self.impact_depth_multiplier = float(self._get("quant_scenario.impact_depth_multiplier", 1.0))

    def estimate(self, legs: List[OptionLeg], option_rows: List[Dict[str, Any]] | None = None) -> TransactionCostEstimate:
        rows = option_rows or []
        row_map = self._row_map(rows)
        entry_turnover = 0.0
        bid_ask_cost = 0.0
        impact_cost = 0.0
        for leg in legs:
            price = float(leg.price or 0.0)
            qty = abs(int(leg.quantity or 0))
            entry_turnover += abs(price * qty)
            row = self._match(row_map, leg)
            bid = self._num(row.get("bid") or row.get("best_bid") or row.get("bid_price")) if row else 0.0
            ask = self._num(row.get("ask") or row.get("best_ask") or row.get("ask_price")) if row else 0.0
            if bid > 0 and ask > 0 and ask >= bid:
                bid_ask_cost += ((ask - bid) / 2.0) * qty
                depth = max(self._num(row.get("bid_qty") or row.get("buy_quantity") or row.get("depth_bid_qty")), self._num(row.get("ask_qty") or row.get("sell_quantity") or row.get("depth_ask_qty")))
                if depth > 0 and qty > depth * self.impact_depth_multiplier:
                    impact_cost += (qty / max(depth, 1.0) - self.impact_depth_multiplier) * (ask - bid) * qty * 0.25
            elif price > 0:
                bid_ask_cost += price * qty * 0.0025
        raw_charges = self.charges_model.estimate_entry_exit(legs)
        slippage_cost = entry_turnover * (self.default_slippage_pct / 100.0)
        total = float(raw_charges.total) + bid_ask_cost + slippage_cost + impact_cost
        qty_total = sum(abs(int(l.quantity or 0)) for l in legs) or 1
        return TransactionCostEstimate(
            entry_turnover=round(entry_turnover, 2),
            exit_turnover_estimate=round(entry_turnover, 2),
            brokerage_and_taxes=round(float(raw_charges.total), 2),
            bid_ask_cost=round(bid_ask_cost, 2),
            slippage_cost=round(slippage_cost, 2),
            impact_cost=round(max(0.0, impact_cost), 2),
            total_cost=round(max(0.0, total), 2),
            cost_per_unit=round(max(0.0, total) / qty_total, 4),
            diagnostics={"rows_used": len(rows), "slippage_pct": self.default_slippage_pct},
        )

    def _row_map(self, rows: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        out = {}
        for r in rows:
            key = self._key(r.get("tradingsymbol") or r.get("symbol") or "", r.get("strike"), r.get("option_type"))
            out[key] = r
        return out

    def _match(self, row_map: Dict[str, Dict[str, Any]], leg: OptionLeg) -> Dict[str, Any]:
        if leg.tradingsymbol:
            for k, r in row_map.items():
                if str(leg.tradingsymbol).upper() in k:
                    return r
        return row_map.get(self._key("", leg.strike, leg.option_type.value), {})

    def _key(self, symbol: Any, strike: Any, opt: Any) -> str:
        return f"{str(symbol).upper()}|{round(self._num(strike),2)}|{str(opt).upper()}"

    def _num(self, v: Any) -> float:
        try:
            return float(v or 0.0)
        except Exception:
            return 0.0

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default) if self.settings is not None else default
        except Exception:
            return default
