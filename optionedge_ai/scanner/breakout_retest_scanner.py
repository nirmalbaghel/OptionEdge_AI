from __future__ import annotations

from typing import Any, Iterable, Optional
from optionedge_ai.common.numerics import clamp
from .scan_models import Candle, ScanSignal


class BreakoutRetestScanner:
    """Detects breakout, breakdown, retest confirmation and fake breakout traps."""

    def __init__(self, lookback: int = 24, retest_tolerance_pct: float = 0.08):
        self.lookback = lookback
        self.retest_tolerance_pct = retest_tolerance_pct

    def scan(self, instrument: str, timeframe: str, candles: Iterable[Any]) -> Optional[ScanSignal]:
        cs = [Candle.from_any(c) for c in candles]
        if len(cs) < self.lookback + 3:
            return None
        prev = cs[-self.lookback-1:-1]
        last = cs[-1]
        recent_high = max(c.high for c in prev)
        recent_low = min(c.low for c in prev)
        tol = last.close * self.retest_tolerance_pct / 100.0
        breakout = last.close > recent_high
        breakdown = last.close < recent_low
        retest_up = abs(last.low - recent_high) <= tol and last.close > recent_high
        retest_down = abs(last.high - recent_low) <= tol and last.close < recent_low
        fake_up = max(c.high for c in cs[-3:]) > recent_high and last.close < recent_high
        fake_down = min(c.low for c in cs[-3:]) < recent_low and last.close > recent_low
        if breakout or retest_up:
            kind, direction, score = ("RETEST", "BULLISH", 78) if retest_up else ("BREAKOUT", "BULLISH", 68)
            reason = f"price closed above range high {round(recent_high,2)}"
        elif breakdown or retest_down:
            kind, direction, score = ("RETEST", "BEARISH", -78) if retest_down else ("BREAKDOWN", "BEARISH", -68)
            reason = f"price closed below range low {round(recent_low,2)}"
        elif fake_up:
            kind, direction, score, reason = "FAKE_BREAKOUT", "BEARISH", -72, f"buy-side sweep above {round(recent_high,2)} failed"
        elif fake_down:
            kind, direction, score, reason = "FAKE_BREAKOUT", "BULLISH", 72, f"sell-side sweep below {round(recent_low,2)} failed"
        else:
            return None
        return ScanSignal(
            signal_type=kind,
            instrument=instrument,
            timeframe=timeframe,
            direction=direction,
            confidence=clamp(abs(score)),
            score=score,
            price_level=last.close,
            invalidation_level=recent_high if direction == "BULLISH" else recent_low,
            reasons=[reason],
            evidence={"range_high": recent_high, "range_low": recent_low, "tolerance": tol},
        )

    detect = scan
