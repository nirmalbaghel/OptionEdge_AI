from __future__ import annotations
from optionedge_ai.contracts.enums import OptionType
from .black_scholes import BlackScholesEngine

class ImpliedVolatilitySolver:
    """Robust bisection IV solver. Avoids SciPy dependency for production portability."""
    def solve(self, market_price: float, spot: float, strike: float, t_years: float, rate: float, option_type: OptionType) -> float:
        if market_price <= 0 or spot <= 0 or strike <= 0 or t_years <= 0:
            return 0.0
        low, high = 0.0001, 5.0
        for _ in range(80):
            mid = (low + high) / 2
            price = BlackScholesEngine.price(spot, strike, t_years, rate, mid, option_type)
            if abs(price - market_price) < 0.01:
                return mid
            if price > market_price:
                high = mid
            else:
                low = mid
        return (low + high) / 2
