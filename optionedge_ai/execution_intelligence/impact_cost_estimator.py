from __future__ import annotations
from typing import Optional


def pct(a: float, b: float) -> float:
    try:
        return abs(float(a) - float(b)) / max(abs(float(b)), 0.01) * 100.0
    except Exception:
        return 999.0


class ImpactCostEstimator:
    """Depth-aware option leg impact proxy. No dummy data is generated.

    If bid/ask/depth is unavailable, the estimate is intentionally punitive so
    the smart execution gate fails closed upstream.
    """

    def estimate_leg_impact_pct(self, *, transaction: str, quantity: int, bid: Optional[float], ask: Optional[float], bid_qty: int, ask_qty: int, reference_price: float) -> float:
        if reference_price <= 0 or bid is None or ask is None or bid <= 0 or ask <= 0:
            return 999.0
        executable_depth = ask_qty if str(transaction).upper() == "BUY" else bid_qty
        depth_ratio = float(executable_depth or 0) / max(float(quantity or 1), 1.0)
        half_spread_pct = pct(ask, bid) / 2.0
        depth_penalty = 0.0 if depth_ratio >= 2.0 else (2.0 - depth_ratio) * half_spread_pct
        return round(max(0.0, half_spread_pct + depth_penalty), 4)
