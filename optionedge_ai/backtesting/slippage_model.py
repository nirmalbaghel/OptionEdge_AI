from __future__ import annotations
from optionedge_ai.common.numerics import safe_float
class SlippageModel:
    def estimate(self, price: float, side: str, spread: float = 0.0, volatility_pct: float = 0.0, liquidity_score: float = 80.0) -> float:
        base=safe_float(spread)/2.0 + safe_float(price)*safe_float(volatility_pct)/10000.0
        liquidity_penalty=max(0.0, 70.0-safe_float(liquidity_score))/70.0*safe_float(price)*0.001
        slip=base+liquidity_penalty
        return round(slip if str(side).upper()=="BUY" else -slip,4)
