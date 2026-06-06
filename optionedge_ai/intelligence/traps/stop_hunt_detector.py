from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get, rng, close_location

@dataclass
class StopHuntResult:
    stop_hunt_status: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class StopHuntDetector:
    def __init__(self, wick_ratio: float = 0.45) -> None: self.wick_ratio = wick_ratio
    def evaluate(self, candles: list[dict[str, Any]] | None = None) -> StopHuntResult:
        candles = candles or []
        if len(candles) < 6:
            return StopHuntResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need swing history for stop-hunt detection"])
        latest = candles[-1]
        prev = candles[:-1][-8:]
        prev_high = max(sf(get(c, "high")) for c in prev)
        prev_low = min(sf(get(c, "low")) for c in prev if sf(get(c, "low")) > 0)
        h, l, c = sf(get(latest, "high")), sf(get(latest, "low")), sf(get(latest, "close"))
        r = rng(latest)
        if r <= 0:
            return StopHuntResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Invalid latest candle range"])
        upper_wick = h - max(sf(get(latest, "open")), c)
        lower_wick = min(sf(get(latest, "open")), c) - l
        if h > prev_high and upper_wick / r >= self.wick_ratio and close_location(latest) < 0.5:
            return StopHuntResult("STOP_HUNT_ABOVE_SWING_HIGH", 76.0, "OK", "REDUCE_BULLISH_OR_WAIT", ["Sweep above recent swing high rejected with long upper wick"])
        if l < prev_low and lower_wick / r >= self.wick_ratio and close_location(latest) > 0.5:
            return StopHuntResult("STOP_HUNT_BELOW_SWING_LOW", 76.0, "OK", "REDUCE_BEARISH_OR_WAIT", ["Sweep below recent swing low rejected with long lower wick"])
        return StopHuntResult("NO_STOP_HUNT", 45.0, "OK", "NEUTRAL", ["No equal/swing liquidity sweep pattern detected"])
