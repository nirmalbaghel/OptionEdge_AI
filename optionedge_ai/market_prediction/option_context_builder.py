from __future__ import annotations

from typing import Any, Dict, List

from .math_utils import clamp, safe_float


class OptionContextBuilder:
    """Convert option-chain/greeks information into directional and premium context."""

    def build(self, chain: Any = None, volatility: Any = None) -> Dict[str, Any]:
        if not chain:
            return {"available": False, "direction": "NEUTRAL", "score": 50.0, "reasons": ["Option chain context unavailable"]}
        spot = safe_float(getattr(chain, "spot_price", 0.0))
        pcr = safe_float(getattr(chain, "pcr", 1.0), 1.0)
        ce_wall = safe_float(getattr(chain, "ce_oi_wall", 0.0))
        pe_wall = safe_float(getattr(chain, "pe_oi_wall", 0.0))
        liquidity = safe_float(getattr(chain, "liquidity_score", 50.0), 50.0)
        spread = safe_float(getattr(chain, "spread_score", 50.0), 50.0)
        oi_score = safe_float(getattr(chain, "oi_score", 50.0), 50.0)
        direction = "NEUTRAL"
        directional_score = 50.0
        reasons: List[str] = []
        if pcr >= 1.08:
            direction = "BULLISH"; directional_score += min(18, (pcr - 1.0) * 45); reasons.append("PCR rising/supportive for upside")
        elif pcr <= 0.92:
            direction = "BEARISH"; directional_score -= min(18, (1.0 - pcr) * 45); reasons.append("PCR weak/supportive for downside")
        if pe_wall and spot and abs(spot - pe_wall) < abs(spot - ce_wall or spot * 99):
            reasons.append("Spot is closer to PE support wall")
            if direction != "BEARISH": directional_score += 5
        if ce_wall and spot and abs(spot - ce_wall) < abs(spot - pe_wall or spot * 99):
            reasons.append("Spot is closer to CE resistance wall")
            if direction != "BULLISH": directional_score -= 5
        iv = safe_float(getattr(volatility, "implied_vol", 0.0)) if volatility else 0.0
        vol_state = str(getattr(volatility, "volatility_state", "UNKNOWN")) if volatility else "UNKNOWN"
        premium_decay = "LOW"
        if vol_state in {"FAVOR_SELLING", "LOW_IV", "IV_CONTRACTION"}:
            premium_decay = "HIGH"; reasons.append("Volatility setup can hurt option buyers")
        elif vol_state in {"FAVOR_BUYING", "IV_EXPANSION", "HIGH_IV"}:
            premium_decay = "LOW"; reasons.append("Volatility setup can support option premium expansion")
        else:
            premium_decay = "MEDIUM"
        quality = clamp((liquidity + spread + oi_score) / 3)
        return {
            "available": True,
            "direction": direction,
            "score": round(clamp(directional_score), 2),
            "quality_score": round(quality, 2),
            "pcr": pcr,
            "ce_wall": ce_wall,
            "pe_wall": pe_wall,
            "premium_decay_risk": premium_decay,
            "volatility_state": vol_state,
            "implied_vol": iv,
            "reasons": reasons or ["Option chain is neutral"],
        }
