from __future__ import annotations
import math

class ForwardPriceModel:
    """Spot/futures reference and no-arbitrage forward estimate."""
    def reference_spot(self, spot: float, future: float | None=None, blend_weight: float=0.65) -> float:
        if future and future>0 and spot>0:
            return blend_weight*float(future)+(1-blend_weight)*float(spot)
        return float(spot)
    def forward(self, spot: float, t_years: float, rate: float, dividend_yield: float=0.0, future: float | None=None) -> float:
        if future and future>0:
            return float(future)
        return float(spot)*math.exp((rate-dividend_yield)*max(t_years,0.0))
