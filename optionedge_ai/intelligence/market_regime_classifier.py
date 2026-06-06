from __future__ import annotations

from typing import Any, Dict

from optionedge_ai.contracts.enums import MarketRegime
from .models import IntelligenceCheck
from .utils import clamp, enum_value, safe_float


class MarketRegimeIntelligenceEngine:
    """A-to-Z pre-trade market tradability check.

    This is intentionally stricter than the legacy regime scorecard. It answers
    the first question before any trade: is the market tradable for directional
    option risk right now, or should the system wait?
    """

    def analyze(self, instrument: str, market: Any, regime: Any, volatility: Any, chain: Any, prediction: Dict[str, Any] | None, chart: Any) -> IntelligenceCheck:
        prediction = prediction or {}
        primary = enum_value(getattr(regime, "primary_regime", None))
        vol_state = enum_value(getattr(volatility, "volatility_state", "UNKNOWN"))
        trend_score = safe_float(getattr(regime, "trend_score", 0.0), 0.0)
        range_score = safe_float(getattr(regime, "range_score", 0.0), 0.0)
        chop_score = safe_float(getattr(regime, "chop_score", 0.0), 0.0)
        vol_score = safe_float(getattr(regime, "volatility_score", 0.0), 0.0)
        chart_score = safe_float(getattr(chart, "chart_score", 0.0), 0.0)
        confidence = safe_float(getattr(regime, "confidence", 0.0), 0.0)
        permission = str(prediction.get("trade_permission_impact") or "").upper()
        no_trade_risk = str(prediction.get("no_trade_risk") or "").upper()
        premium_decay_risk = str(prediction.get("premium_decay_risk") or "").upper()

        reasons = []
        warnings = []
        hard = False
        if primary in {MarketRegime.NO_TRADE.value, "NO_TRADE", "EVENT_RISK"}:
            hard = True; reasons.append(f"Market regime is {primary}; trading must be blocked until risk clears")
        if primary in {"SIDEWAYS", "CHOPPY"} and trend_score < 45:
            warnings.append("Market is sideways/choppy; directional option trades need stronger MTF confirmation")
        if chop_score >= 68 and chart_score < 65:
            hard = True; reasons.append("High chop + weak chart quality creates false-signal risk")
        if permission == "BLOCK_NO_TRADE":
            hard = True; reasons.append("Market prediction layer returned BLOCK_NO_TRADE")
        if no_trade_risk in {"HIGH", "VERY_HIGH", "EXTREME"}:
            hard = True; reasons.append(f"Prediction no-trade risk is {no_trade_risk}")
        if premium_decay_risk == "HIGH" and primary in {"SIDEWAYS", "CHOPPY", "LOW_VOL"}:
            warnings.append("Premium decay risk is high in non-trending market")
        if safe_float(getattr(chain, "liquidity_score", 50), 50) < 35:
            hard = True; reasons.append("Option chain liquidity is too weak")
        if safe_float(getattr(chain, "spread_score", 50), 50) < 35:
            hard = True; reasons.append("Bid-ask spread score is too weak")
        if confidence < 35:
            warnings.append("Regime confidence is low; system should prefer WAIT unless other gates are strong")

        # Tradability is a bounded score. It is not a profit prediction.
        tradability = 50 + (trend_score - range_score) * 0.18 - chop_score * 0.18 + vol_score * 0.08 + chart_score * 0.12
        if primary in {"TREND_UP", "TREND_DOWN", "BREAKOUT", "RANGE_EXPANSION"}:
            tradability += 12
        if primary in {"SIDEWAYS", "CHOPPY"}:
            tradability -= 10
        if hard:
            tradability = min(tradability, 34)
        action = "REJECT" if hard else ("WATCH" if tradability < 55 else "ALLOW")
        return IntelligenceCheck(
            name="market_regime_intelligence",
            approved=not hard,
            action=action,
            score=round(clamp(tradability), 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or [f"Regime={primary}, volatility={vol_state}, tradability_score={round(clamp(tradability), 2)}"],
            warnings=warnings,
            metrics={
                "instrument": instrument,
                "regime": primary,
                "volatility_state": vol_state,
                "trend_score": trend_score,
                "range_score": range_score,
                "chop_score": chop_score,
                "regime_confidence": confidence,
                "tradability_score": round(clamp(tradability), 2),
                "prediction_permission": permission or "UNKNOWN",
                "no_trade_risk": no_trade_risk or "UNKNOWN",
            },
        )
