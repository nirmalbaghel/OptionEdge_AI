from __future__ import annotations

from typing import Any, Dict, List

from .models import IntelligenceCheck
from .utils import candle_field, clamp, enum_value, last_candles, pct_change, safe_float


class TrendDayClassifier:
    """Classifies whether the session is a normal range day or a strong trend day.

    This module is intentionally data-driven and does not use a fixed user guess.
    It combines higher-timeframe structure, chart direction, regime scores, VWAP/gap
    hints when available, and option-chain liquidity to decide whether a lunch-time
    pullback should still be treated as a continuation opportunity.
    """

    def evaluate(self, *, instrument: str, market: Any, mtf_candles: Dict[str, Any] | None, regime: Any, chain: Any, chart: Any, prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        mtf_candles = mtf_candles or {}
        tf = {name: self._tf_metrics(mtf_candles.get(name) or mtf_candles.get(name.upper()) or []) for name in ("30m", "15m", "5m", "3m", "1m")}
        chart_dir = str(getattr(chart, "final_direction", "NEUTRAL") or "NEUTRAL").upper()
        if chart_dir not in {"BULLISH", "BEARISH"}:
            chart_dir = self._dominant([tf["30m"]["direction"], tf["15m"]["direction"], tf["5m"]["direction"]])
        structure_dir = self._dominant([tf["30m"]["direction"], tf["15m"]["direction"]])
        fast_dir = self._dominant([tf["5m"]["direction"], tf["3m"]["direction"], tf["1m"]["direction"]])

        trend_score = safe_float(getattr(regime, "trend_score", 0), 0)
        range_score = safe_float(getattr(regime, "range_score", 0), 0)
        chop_score = safe_float(getattr(regime, "chop_score", 0), 0)
        confidence = safe_float(getattr(regime, "confidence", 0), 0)
        primary = enum_value(getattr(regime, "primary_regime", "UNKNOWN"))
        chart_score = safe_float(getattr(chart, "chart_score", 0), 0)
        liquidity = safe_float(getattr(chain, "liquidity_score", 55), 55)
        spread = safe_float(getattr(chain, "spread_score", 55), 55)

        bias = str(prediction.get("market_move_bias") or prediction.get("next_candle_bias") or "").upper()
        pred_dir = "BULLISH" if "BULL" in bias or "UP" in bias else ("BEARISH" if "BEAR" in bias or "DOWN" in bias else "NEUTRAL")

        direction_votes = [d for d in [chart_dir, structure_dir, fast_dir, pred_dir] if d in {"BULLISH", "BEARISH"}]
        direction = self._dominant(direction_votes)
        alignment = (sum(1 for d in direction_votes if d == direction) / len(direction_votes) * 100.0) if direction_votes else 0.0

        # Higher-timeframe directional movement and persistence are strong trend-day clues.
        htf_move = max(abs(tf["30m"]["change_pct"]), abs(tf["15m"]["change_pct"]))
        impulse = max(tf["30m"]["momentum"], tf["15m"]["momentum"], tf["5m"]["momentum"])
        continuation_structure = structure_dir == direction and fast_dir in {direction, "NEUTRAL"}

        score = 35.0
        score += max(0.0, trend_score - 50.0) * 0.55
        score += max(0.0, chart_score - 55.0) * 0.35
        score += max(0.0, alignment - 50.0) * 0.35
        score += min(htf_move * 8.0, 14.0)
        score += min(impulse * 10.0, 10.0)
        score += 8.0 if continuation_structure else -8.0
        score += 5.0 if primary in {"TREND_UP", "TREND_DOWN", "BREAKOUT", "RANGE_EXPANSION"} else 0.0
        score -= max(0.0, range_score - trend_score) * 0.25
        score -= max(0.0, chop_score - 60.0) * 0.30
        score -= 8.0 if liquidity < 45 or spread < 45 else 0.0
        score = clamp(score)

        if direction == "BULLISH" and score >= 72:
            day_type = "STRONG_BULLISH_TREND_DAY"
        elif direction == "BEARISH" and score >= 72:
            day_type = "STRONG_BEARISH_TREND_DAY"
        elif score >= 60 and direction in {"BULLISH", "BEARISH"}:
            day_type = f"MODERATE_{direction}_TREND_DAY"
        elif primary in {"SIDEWAYS", "CHOPPY"} or range_score >= trend_score:
            day_type = "RANGE_OR_CHOP_DAY"
        else:
            day_type = "NORMAL_DAY"

        approved = day_type.startswith("STRONG_") or day_type.startswith("MODERATE_")
        reasons = [f"Trend day={day_type}, direction={direction}, score={round(score,2)}, HTF={structure_dir}, fast={fast_dir}"]
        warnings: List[str] = []
        if day_type == "RANGE_OR_CHOP_DAY":
            warnings.append("Market is behaving more like range/chop than a clean trend day")
        if direction in {"BULLISH", "BEARISH"} and alignment < 70:
            warnings.append("Directional votes are not fully aligned across engines")
        return IntelligenceCheck(
            name="trend_day_classifier",
            approved=approved,
            action="ALLOW" if approved else "WATCH",
            score=round(score, 2),
            severity="INFO" if approved else "WARN",
            reasons=reasons,
            warnings=warnings,
            metrics={
                "instrument": instrument,
                "trend_day_type": day_type,
                "trend_day_direction": direction,
                "trend_day_score": round(score, 2),
                "direction_alignment_pct": round(alignment, 2),
                "structure_direction": structure_dir,
                "fast_direction": fast_dir,
                "chart_direction": chart_dir,
                "prediction_direction": pred_dir,
                "htf_move_pct": round(htf_move, 4),
                "impulse_score": round(impulse, 3),
                "timeframes": tf,
            },
        )

    def _tf_metrics(self, candles: List[Any]) -> Dict[str, Any]:
        rows = last_candles(candles, 20)
        if len(rows) < 2:
            return {"direction": "NEUTRAL", "change_pct": 0.0, "candles": len(rows), "momentum": 0.0, "higher_high_low": False, "lower_high_low": False}
        first = candle_field(rows[0], "close") or candle_field(rows[0], "open")
        last = candle_field(rows[-1], "close")
        change = pct_change(first, last)
        highs = [candle_field(c, "high") for c in rows[-5:]]
        lows = [candle_field(c, "low") for c in rows[-5:]]
        bodies = [abs(candle_field(c, "close") - candle_field(c, "open")) for c in rows[-5:]]
        ranges = [abs(candle_field(c, "high") - candle_field(c, "low")) for c in rows[-5:]]
        avg_range = sum(ranges) / len(ranges) if ranges else 0.0
        momentum = (sum(bodies) / len(bodies) / avg_range) if avg_range and bodies else 0.0
        hhhl = len(highs) >= 3 and highs[-1] >= highs[0] and lows[-1] >= lows[0]
        lhl = len(highs) >= 3 and highs[-1] <= highs[0] and lows[-1] <= lows[0]
        threshold = 0.05 if len(rows) <= 5 else 0.075
        direction = "BULLISH" if change > threshold or hhhl and change > 0 else ("BEARISH" if change < -threshold or lhl and change < 0 else "NEUTRAL")
        return {"direction": direction, "change_pct": round(change, 4), "candles": len(rows), "momentum": round(momentum, 3), "higher_high_low": hhhl, "lower_high_low": lhl}

    def _dominant(self, dirs: List[str]) -> str:
        dirs = [d for d in dirs if d in {"BULLISH", "BEARISH"}]
        if not dirs:
            return "NEUTRAL"
        return "BULLISH" if dirs.count("BULLISH") >= dirs.count("BEARISH") else "BEARISH"
