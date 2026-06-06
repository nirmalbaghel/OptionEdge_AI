from __future__ import annotations
from typing import Iterable
from optionedge_ai.contracts.enums import TransactionType
from optionedge_ai.contracts.models import OptionLeg


class AdaptiveLimitPriceEngine:
    """Computes fair spread and leg reference prices without hardcoded premiums."""

    def fair_spread_price(self, legs: Iterable[OptionLeg]) -> float:
        total = 0.0
        for leg in legs:
            price = float(leg.price or 0.0)
            sign = 1.0 if leg.transaction == TransactionType.BUY else -1.0
            total += sign * price
        return round(total, 4)

    def expected_fill_price(self, fair_spread: float, execution_style: str, side: str = "ENTRY") -> float:
        # Spread-level price reference. Actual broker implementation still places
        # leg orders, but the expected fill summary uses strategy-unit spread.
        style = str(execution_style).upper()
        bump = 0.0
        if style == "PASSIVE_LIMIT":
            bump = -0.0025
        elif style == "MID_LIMIT":
            bump = 0.0
        elif style == "AGGRESSIVE_LIMIT":
            bump = 0.005
        elif style == "EMERGENCY_MARKET":
            bump = 0.015
        return round(fair_spread * (1 + bump), 4)
