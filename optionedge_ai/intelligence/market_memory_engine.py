from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class MarketMemoryEngine:
    """Builds compact day-memory so lunch pullbacks are not treated as random noise."""

    def evaluate(self, *, market: Any, regime: Any, trend_day: IntelligenceCheck, chart: Any, chain: Any = None,
                 prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        open_price = safe_float(getattr(market, "day_open", 0), 0)
        spot = safe_float(getattr(market, "spot_price", 0), 0)
        high = safe_float(getattr(market, "day_high", spot), spot)
        low = safe_float(getattr(market, "day_low", spot), spot)
        move_pct = ((spot - open_price) / open_price * 100.0) if open_price else 0.0
        range_pct = ((high - low) / spot * 100.0) if spot else 0.0
        direction = str(getattr(chart, "final_direction", prediction.get("direction", "NEUTRAL")) or "NEUTRAL").upper()
        trend_type = str(trend_day.metrics.get("trend_day_type", "NORMAL_DAY"))
        oi_score = safe_float(getattr(chain, "oi_score", 50), 50) if chain is not None else 50
        reasons: List[str] = []
        warnings: List[str] = []
        score = 60.0
        memory_state = "NORMAL_DAY_MEMORY"
        if trend_type.startswith("STRONG_BULLISH") or (move_pct > 0.45 and direction == "BULLISH" and oi_score >= 50):
            memory_state = "BULLISH_TREND_DAY_MEMORY_ACTIVE"
            score += 18
            reasons.append("Day memory supports bullish trend continuation if pullback structure holds.")
        elif trend_type.startswith("STRONG_BEARISH") or (move_pct < -0.45 and direction == "BEARISH" and oi_score >= 50):
            memory_state = "BEARISH_TREND_DAY_MEMORY_ACTIVE"
            score += 18
            reasons.append("Day memory supports bearish trend continuation if pullback structure holds.")
        elif range_pct < 0.45:
            memory_state = "RANGE_BOUND_MEMORY_ACTIVE"
            score -= 5
            warnings.append("Day memory shows narrow range; avoid forcing directional trades.")
        else:
            reasons.append("Day memory is neutral; use normal gates.")
        return IntelligenceCheck(
            name="market_memory_engine",
            approved=True,
            action="ALLOW",
            score=round(clamp(score),2),
            severity="INFO" if not warnings else "WARN",
            reasons=reasons,
            warnings=warnings,
            metrics={"memory_state": memory_state, "day_move_pct": round(move_pct,3), "day_range_pct": round(range_pct,3), "chart_direction": direction, "trend_day_type": trend_type, "oi_score": round(oi_score,2)},
        )
