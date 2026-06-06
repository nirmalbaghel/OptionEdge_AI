from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .utils import candle_field, clamp, last_candles, safe_float


def _upper(value: Any, default: str = "UNKNOWN") -> str:
    text = str(value if value not in (None, "") else default).upper()
    return text


@dataclass
class TrendMaturityResult:
    status: str
    approved: bool
    score: float
    action: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    next_action: str = ""
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "approved": self.approved,
            "score": round(float(self.score), 4),
            "action": self.action,
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
            "next_action": self.next_action,
            "metrics": dict(self.metrics),
        }


class TrendMaturityAndLateEntryDetector:
    """Classifies whether a directional setup is fresh, tradable, late or exhausted.

    The detector uses only available runtime facts. Missing market fields are not
    invented; instead the score is derived from chart metadata, MTF candles,
    premium/expiry hints, and nearby structure information. It is a hard
    protection layer against chasing a move after the easy option premium has
    already expanded.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.max_vwap_distance_pct = self._get_float("late_entry.max_vwap_distance_pct", 0.75)
        self.max_ema9_distance_pct = self._get_float("late_entry.max_ema9_distance_pct", 0.55)
        self.max_impulse_without_pullback = int(self._get_float("late_entry.max_impulse_legs_without_pullback", 4))
        self.min_retest_score = self._get_float("late_entry.min_retest_score", 45.0)
        self.min_remaining_move_points = self._get_float("late_entry.min_remaining_move_points", 25.0)
        self.high_premium_expansion_pct = self._get_float("late_entry.high_premium_expansion_pct", 35.0)
        self.theta_vs_remaining_move_block_ratio = self._get_float("late_entry.theta_vs_remaining_move_block_ratio", 0.45)

    def evaluate(
        self,
        *,
        instrument: str,
        strategy_name: str,
        market: Any,
        chart: Any,
        mtf_candles: Dict[str, List[Any]] | None = None,
        prediction: Dict[str, Any] | None = None,
        rr: Any = None,
        chain: Any = None,
        strike: Any = None,
    ) -> TrendMaturityResult:
        prediction = prediction or {}
        mtf_candles = mtf_candles or {}
        spot = safe_float(getattr(market, "spot_price", 0.0), 0.0)
        direction = self._direction(strategy_name, chart)
        chart_score = safe_float(getattr(chart, "chart_score", 0.0), 0.0)
        target = self._first_float(getattr(chart, "target_level", None), (getattr(chart, "metadata", {}) or {}).get("target_level"), prediction.get("expected_target"))
        invalidation = self._first_float(getattr(chart, "invalidation_level", None), (getattr(chart, "metadata", {}) or {}).get("invalidation_level"))
        rows_1m = last_candles(mtf_candles.get("1m", []), 30)
        rows_3m = last_candles(mtf_candles.get("3m", []), 20)
        rows_5m = last_candles(mtf_candles.get("5m", []), 20)
        rows = rows_1m or rows_3m or rows_5m

        metrics: Dict[str, Any] = {
            "instrument": instrument,
            "strategy": strategy_name,
            "direction": direction,
            "spot": spot,
            "chart_score": chart_score,
        }
        reasons: List[str] = []
        warnings: List[str] = []
        score = 72.0

        trend_age = self._trend_age(rows, direction)
        impulse_legs = self._impulse_legs_without_pullback(rows, direction)
        extended = self._latest_candle_extended(rows)
        exhaustion = self._exhaustion_wick(rows, direction)
        volume_climax = self._volume_climax(rows)
        vwap_distance_pct = self._distance_pct(spot, self._latest_field(rows, "vwap") or getattr(chart, "vwap", None))
        ema9_distance_pct = self._distance_pct(spot, self._latest_field(rows, "ema9") or (getattr(chart, "metadata", {}) or {}).get("ema9"))
        ema21_distance_pct = self._distance_pct(spot, self._latest_field(rows, "ema21") or (getattr(chart, "metadata", {}) or {}).get("ema21"))
        or_distance_pct = self._opening_range_distance_pct(spot, chart, rows, direction)
        retest_score = self._retest_score(chart, rows, direction)
        remaining_move = self._remaining_move(spot, target, direction, rr)
        premium_expansion_pct = self._premium_expansion_pct(prediction, chain)
        theta_cost = self._theta_cost_proxy(prediction, strike, rr)
        oi_wall_distance = self._oi_wall_distance(spot, chain, direction)

        metrics.update({
            "trend_age_candles": trend_age,
            "impulse_legs_without_pullback": impulse_legs,
            "latest_candle_extended": extended,
            "exhaustion_wick": exhaustion,
            "volume_climax": volume_climax,
            "vwap_distance_pct": vwap_distance_pct,
            "ema9_distance_pct": ema9_distance_pct,
            "ema21_distance_pct": ema21_distance_pct,
            "opening_range_distance_pct": or_distance_pct,
            "breakout_retest_score": retest_score,
            "expected_remaining_move_points": remaining_move,
            "premium_expansion_pct": premium_expansion_pct,
            "theta_cost_proxy": theta_cost,
            "oi_wall_distance_points": oi_wall_distance,
        })

        if chart_score >= 75:
            score += 8
        elif chart_score < 45 and self._directional(strategy_name):
            score -= 18
            warnings.append("CHART_SCORE_WEAK_FOR_DIRECTIONAL_ENTRY")

        if trend_age >= 10:
            score -= 10
            warnings.append("TREND_AGE_MATURE")
        if trend_age >= 16:
            score -= 12
            reasons.append("LATE_ENTRY_TREND_TOO_MATURE")
        if impulse_legs > self.max_impulse_without_pullback and retest_score < self.min_retest_score:
            score -= min(18, (impulse_legs - self.max_impulse_without_pullback) * 5)
            reasons.append("LATE_CHASE_IMPULSE_WITHOUT_PULLBACK")
        if extended:
            score -= 12
            warnings.append("LATEST_CANDLE_EXTENDED_WAIT_FOR_PULLBACK")
        if vwap_distance_pct is not None and vwap_distance_pct > self.max_vwap_distance_pct and trend_age >= 5 and retest_score < self.min_retest_score:
            score -= 12
            reasons.append("PRICE_FAR_FROM_VWAP")
        if ema9_distance_pct is not None and ema9_distance_pct > self.max_ema9_distance_pct and trend_age >= 5:
            score -= 8
            warnings.append("PRICE_FAR_FROM_EMA9")
        if or_distance_pct is not None and or_distance_pct > 1.1:
            score -= 6
            warnings.append("PRICE_EXTENDED_FROM_OPENING_RANGE")
        if exhaustion:
            score -= 18
            reasons.append("EXHAUSTION_WICK_RISK")
        if volume_climax:
            score -= 10
            warnings.append("VOLUME_CLIMAX_RISK")
        if retest_score < self.min_retest_score and trend_age >= 6:
            score -= 9
            warnings.append("BREAKOUT_RETEST_NOT_CONFIRMED")
        if remaining_move is not None and remaining_move < self.min_remaining_move_points:
            score -= 14
            reasons.append("EXPECTED_REMAINING_MOVE_NOT_ENOUGH")
        if premium_expansion_pct is not None and premium_expansion_pct >= self.high_premium_expansion_pct:
            score -= 16
            reasons.append("PREMIUM_EXPANSION_RISK")
        if theta_cost is not None and remaining_move is not None and remaining_move > 0:
            ratio = theta_cost / remaining_move
            metrics["theta_to_remaining_move_ratio"] = round(ratio, 4)
            if ratio >= self.theta_vs_remaining_move_block_ratio:
                score -= 15
                reasons.append("THETA_COST_TOO_HIGH_FOR_REMAINING_MOVE")
        if oi_wall_distance is not None and oi_wall_distance < self.min_remaining_move_points:
            score -= 8
            warnings.append("NEARBY_OI_WALL_LIMITS_REWARD")

        score = clamp(score)
        status = "CONTINUATION_OK"
        action = "ALLOW"
        next_action = "Proceed to remaining approval gates."
        approved = True
        reason_set = set(reasons)
        if "PREMIUM_EXPANSION_RISK" in reason_set:
            status = "PREMIUM_EXPANSION_RISK"
            action = "NO_TRADE"
            next_action = "Wait for premium cool-off or a lower-risk structure."
            approved = False
        elif {"LATE_ENTRY_TREND_TOO_MATURE", "LATE_CHASE_IMPULSE_WITHOUT_PULLBACK", "PRICE_FAR_FROM_VWAP"} & reason_set and score < 62:
            status = "LATE_CHASE"
            action = "WAIT"
            next_action = "Wait for pullback/retest before considering entry."
            approved = False
        elif "EXHAUSTION_WICK_RISK" in reason_set and score < 68:
            status = "EXHAUSTION_RISK"
            action = "NO_TRADE"
            next_action = "Avoid chasing exhaustion; wait for fresh structure."
            approved = False
        elif retest_score < self.min_retest_score and (extended or trend_age >= 8):
            status = "WAIT_FOR_RETEST"
            action = "WAIT"
            next_action = "Wait for breakout retest / controlled pullback."
            approved = False
        elif trend_age <= 4 and not extended and score >= 70:
            status = "FRESH_TREND"
            action = "ALLOW"
            next_action = "Fresh setup; continue through risk and execution gates."
            approved = True
        elif score < 55:
            status = "LATE_CHASE"
            action = "WAIT"
            next_action = "Score too weak after maturity checks; wait for cleaner entry."
            approved = False

        if not reasons:
            reasons.append("Trend maturity accepted")
        return TrendMaturityResult(status=status, approved=approved, score=round(score, 2), action=action, reasons=sorted(set(reasons)), warnings=sorted(set(warnings)), next_action=next_action, metrics=metrics)

    def _directional(self, strategy_name: str) -> bool:
        s = (strategy_name or "").lower()
        return any(x in s for x in ("bull", "bear", "debit", "momentum", "breakout", "call", "put"))

    def _direction(self, strategy_name: str, chart: Any) -> str:
        s = (strategy_name or "").lower()
        if "bull" in s or "call" in s:
            return "BULLISH"
        if "bear" in s or "put" in s:
            return "BEARISH"
        return _upper(getattr(chart, "final_direction", None), "NEUTRAL")

    def _trend_age(self, rows: List[Any], direction: str) -> int:
        if not rows:
            return 0
        count = 0
        for c in reversed(rows):
            o = candle_field(c, "open")
            close = candle_field(c, "close")
            if direction == "BEARISH" and close < o:
                count += 1
            elif direction == "BULLISH" and close > o:
                count += 1
            else:
                break
        return count

    def _impulse_legs_without_pullback(self, rows: List[Any], direction: str) -> int:
        if not rows:
            return 0
        closes = [candle_field(c, "close") for c in rows if candle_field(c, "close")]
        if len(closes) < 3:
            return 0
        count = 0
        prev = closes[-1]
        for close in reversed(closes[:-1]):
            if direction == "BULLISH" and prev >= close:
                count += 1
            elif direction == "BEARISH" and prev <= close:
                count += 1
            else:
                break
            prev = close
        return count

    def _latest_candle_extended(self, rows: List[Any]) -> bool:
        if len(rows) < 5:
            return False
        ranges = [abs(candle_field(c, "high") - candle_field(c, "low")) for c in rows if candle_field(c, "high") and candle_field(c, "low")]
        if len(ranges) < 5:
            return False
        avg = sum(ranges[:-1]) / max(1, len(ranges) - 1)
        return bool(avg and ranges[-1] > avg * 1.85)

    def _exhaustion_wick(self, rows: List[Any], direction: str) -> bool:
        if not rows:
            return False
        c = rows[-1]
        high, low, close, open_ = candle_field(c, "high"), candle_field(c, "low"), candle_field(c, "close"), candle_field(c, "open")
        rng = high - low if high and low else 0.0
        if rng <= 0:
            return False
        upper = high - max(open_, close)
        lower = min(open_, close) - low
        if direction == "BULLISH":
            return upper / rng >= 0.45 and close < high - rng * 0.28
        if direction == "BEARISH":
            return lower / rng >= 0.45 and close > low + rng * 0.28
        return False

    def _volume_climax(self, rows: List[Any]) -> bool:
        vols = [candle_field(c, "volume") for c in rows if candle_field(c, "volume")]
        if len(vols) < 6:
            return False
        avg = sum(vols[:-1]) / max(1, len(vols) - 1)
        return bool(avg and vols[-1] > avg * 2.0)

    def _distance_pct(self, spot: float, ref: Any) -> Optional[float]:
        ref_f = self._first_float(ref)
        if not spot or not ref_f:
            return None
        return round(abs(spot - ref_f) / spot * 100.0, 4)

    def _opening_range_distance_pct(self, spot: float, chart: Any, rows: List[Any], direction: str) -> Optional[float]:
        meta = getattr(chart, "metadata", {}) or {}
        or_high = self._first_float(meta.get("opening_range_high"), meta.get("or_high"))
        or_low = self._first_float(meta.get("opening_range_low"), meta.get("or_low"))
        if or_high is None and rows:
            first = rows[:5]
            highs = [candle_field(c, "high") for c in first if candle_field(c, "high")]
            lows = [candle_field(c, "low") for c in first if candle_field(c, "low")]
            or_high = max(highs) if highs else None
            or_low = min(lows) if lows else None
        ref = or_high if direction == "BULLISH" else or_low
        return self._distance_pct(spot, ref)

    def _retest_score(self, chart: Any, rows: List[Any], direction: str) -> float:
        score = safe_float(getattr(chart, "retest_score", None), 0.0)
        if score:
            return score
        meta = getattr(chart, "metadata", {}) or {}
        score = safe_float(meta.get("retest_score"), 0.0)
        if score:
            return score
        if not rows:
            return 50.0
        latest_low = candle_field(rows[-1], "low")
        latest_high = candle_field(rows[-1], "high")
        ema9 = self._latest_field(rows, "ema9")
        vwap = self._latest_field(rows, "vwap")
        if direction == "BULLISH" and ((ema9 and latest_low <= ema9) or (vwap and latest_low <= vwap)):
            return 72.0
        if direction == "BEARISH" and ((ema9 and latest_high >= ema9) or (vwap and latest_high >= vwap)):
            return 72.0
        return 42.0

    def _remaining_move(self, spot: float, target: Optional[float], direction: str, rr: Any) -> Optional[float]:
        if target and spot:
            if direction == "BULLISH":
                return round(max(0.0, target - spot), 4)
            if direction == "BEARISH":
                return round(max(0.0, spot - target), 4)
        max_profit = self._first_float(getattr(rr, "max_profit", None))
        if max_profit is not None:
            return max_profit
        return None

    def _premium_expansion_pct(self, prediction: Dict[str, Any], chain: Any) -> Optional[float]:
        for source in (prediction, getattr(chain, "metadata", {}) or {}):
            val = self._first_float(source.get("premium_expansion_pct"), source.get("premium_expansion"), source.get("premium_change_pct"))
            if val is not None:
                return val
        momentum = _upper(prediction.get("premium_momentum"))
        risk = _upper(prediction.get("premium_decay_risk"))
        if momentum in {"VERY_STRONG", "RISING_FAST"} and risk in {"HIGH", "EXTREME"}:
            return 40.0
        return None

    def _theta_cost_proxy(self, prediction: Dict[str, Any], strike: Any, rr: Any) -> Optional[float]:
        val = self._first_float(prediction.get("theta_cost_per_minute"), prediction.get("theta_cost_proxy"))
        if val is not None:
            return val
        legs = list(getattr(strike, "legs", []) or []) if strike is not None else []
        thetas = [abs(self._first_float(getattr(l, "theta", None)) or 0.0) for l in legs]
        if any(thetas):
            return round(sum(thetas), 4)
        return None

    def _oi_wall_distance(self, spot: float, chain: Any, direction: str) -> Optional[float]:
        if chain is None or not spot:
            return None
        wall = getattr(chain, "ce_oi_wall", None) if direction == "BULLISH" else getattr(chain, "pe_oi_wall", None)
        wall = self._first_float(wall)
        if wall is None:
            return None
        return round(abs(wall - spot), 4)

    def _latest_field(self, rows: List[Any], key: str) -> Optional[float]:
        if not rows:
            return None
        return self._first_float(candle_field(rows[-1], key))

    def _first_float(self, *values: Any) -> Optional[float]:
        for v in values:
            try:
                if v in (None, "", "None", "null"):
                    continue
                return float(v)
            except Exception:
                continue
        return None

    def _get_float(self, key: str, default: float) -> float:
        try:
            return float(self.settings.get(key, default)) if self.settings is not None and hasattr(self.settings, "get") else float(default)
        except Exception:
            return float(default)
