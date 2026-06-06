from __future__ import annotations

from typing import List

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg


class ScenarioPayoffMatrix:
    def entry_cashflow(self, legs: List[OptionLeg]) -> float:
        cash = 0.0
        for leg in legs:
            px = float(leg.price or 0.0)
            sign = 1.0 if leg.transaction == TransactionType.SELL else -1.0
            cash += px * int(leg.quantity or 0) * sign
        return cash

    def terminal_payoff(self, terminal_spot: float, legs: List[OptionLeg], entry_cashflow: float, total_cost: float = 0.0) -> float:
        intrinsic = 0.0
        for leg in legs:
            if leg.option_type == OptionType.CE:
                val = max(0.0, terminal_spot - float(leg.strike))
            else:
                val = max(0.0, float(leg.strike) - terminal_spot)
            sign = 1.0 if leg.transaction == TransactionType.BUY else -1.0
            intrinsic += val * int(leg.quantity or 0) * sign
        return entry_cashflow + intrinsic - total_cost

    def payoff_vector(self, grid: List[float], legs: List[OptionLeg], total_cost: float = 0.0) -> List[float]:
        cash = self.entry_cashflow(legs)
        return [self.terminal_payoff(s, legs, cash, total_cost) for s in grid]
