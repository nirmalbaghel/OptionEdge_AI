from __future__ import annotations

from typing import Any

from .zone_models import ZoneConfig, SupplyDemandZone


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


class ZoneReactionClassifier:
    """Classifies price reaction to a supply/demand zone with no lookahead."""

    def __init__(self, config: ZoneConfig | None = None) -> None:
        self.config = config or ZoneConfig()

    def classify(self, zone: SupplyDemandZone, candles_after_origin: list[dict[str, Any]], current_price: float) -> dict[str, Any]:
        if zone.validity_status == "INVALID" or zone.flip_status == "FLIPPED":
            reaction = "BREAKDOWN" if zone.zone_type == "DEMAND" else "BREAKOUT"
            state = "FLIPPED" if zone.flip_status == "FLIPPED" else "INVALIDATED"
            return {"zone_state": state, "zone_reaction": reaction, "decision_impact": "BLOCK_UNTIL_RECLAIM"}

        tol = max(0.01, current_price * self.config.near_zone_pct)
        touches = [c for c in candles_after_origin if _sf(c.get("low")) <= zone.upper + tol and _sf(c.get("high")) >= zone.lower - tol]
        last = candles_after_origin[-1] if candles_after_origin else {}
        close = _sf(last.get("close"), current_price)
        high = _sf(last.get("high"), current_price)
        low = _sf(last.get("low"), current_price)

        if zone.zone_type == "DEMAND":
            if close < zone.lower:
                return {"zone_state": "BROKEN", "zone_reaction": "BREAKDOWN", "decision_impact": "BLOCK_BULLISH"}
            if low < zone.lower and close > zone.upper:
                return {"zone_state": "HOLDING", "zone_reaction": "FAKE_BREAKDOWN", "decision_impact": "BOOST_BULLISH_AFTER_CONFIRMATION"}
            if touches and close >= zone.midpoint:
                return {"zone_state": "HOLDING" if len(touches) <= self.config.max_retests_for_fresh else "WEAKENED", "zone_reaction": "RETEST_HOLD", "decision_impact": "SUPPORT_BULLISH"}
            return {"zone_state": "FRESH" if zone.retest_count == 0 else "TESTED", "zone_reaction": "REJECTION", "decision_impact": "SUPPORT_BULLISH"}
        else:
            if close > zone.upper:
                return {"zone_state": "BROKEN", "zone_reaction": "BREAKOUT", "decision_impact": "BLOCK_BEARISH"}
            if high > zone.upper and close < zone.lower:
                return {"zone_state": "HOLDING", "zone_reaction": "FAKE_BREAKOUT", "decision_impact": "BOOST_BEARISH_AFTER_CONFIRMATION"}
            if touches and close <= zone.midpoint:
                return {"zone_state": "HOLDING" if len(touches) <= self.config.max_retests_for_fresh else "WEAKENED", "zone_reaction": "RETEST_HOLD", "decision_impact": "RESISTANCE_BEARISH"}
            return {"zone_state": "FRESH" if zone.retest_count == 0 else "TESTED", "zone_reaction": "REJECTION", "decision_impact": "RESISTANCE_BEARISH"}
