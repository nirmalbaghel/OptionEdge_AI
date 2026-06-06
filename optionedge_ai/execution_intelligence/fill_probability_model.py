from __future__ import annotations
from typing import Optional


class FillProbabilityModel:
    """Conservative fill-probability model for option spreads.

    This is deterministic and explainable: high depth, tight spreads and fresh
    quotes increase probability; stale/incomplete quotes fail closed.
    """

    def score(self, *, spread_pct: float, depth_ratio: float, quote_age_seconds: Optional[float], impact_cost_pct: float) -> float:
        if quote_age_seconds is None or quote_age_seconds > 15 or spread_pct >= 999 or impact_cost_pct >= 999:
            return 0.0
        score = 100.0
        score -= min(45.0, max(0.0, spread_pct) * 4.0)
        score -= min(35.0, max(0.0, impact_cost_pct) * 5.0)
        if depth_ratio < 1.0:
            score -= 30.0
        elif depth_ratio < 2.0:
            score -= 12.0
        if quote_age_seconds > 7:
            score -= 20.0
        elif quote_age_seconds > 3:
            score -= 8.0
        return round(max(0.0, min(100.0, score)), 2)
