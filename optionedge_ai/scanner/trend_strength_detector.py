from __future__ import annotations

from typing import Any, Iterable, List, Optional

from optionedge_ai.common.numerics import clamp, ema, safe_float, slope
from .scan_models import Candle, ScanSignal


class TrendStrengthDetector:
    """Institutional-style intraday trend strength detector.

    Combines EMA stack, linear-regression slope, impulse quality and higher-high/
    higher-low structure. It deliberately returns confidence, not a blind entry.
    """

    def __init__(self, fast: int = 9, mid: int = 21, slow: int = 50, lookback: int = 40):
        self.fast = fast
        self.mid = mid
        self.slow = slow
        self.lookback = lookback

    def detect(self, instrument: str, timeframe: str, candles: Iterable[Any]) -> Optional[ScanSignal]:
        cs = [Candle.from_any(c) for c in candles]
        if len(cs) < max(self.slow, 20):
            return None
        closes = [c.close for c in cs]
        highs = [c.high for c in cs]
        lows = [c.low for c in cs]
        ef, em, es = ema(closes, self.fast), ema(closes, self.mid), ema(closes, self.slow)
        up_stack = ef[-1] > em[-1] > es[-1]
        down_stack = ef[-1] < em[-1] < es[-1]
        trend_slope = slope(closes, min(self.lookback, len(closes)))
        rel_slope = trend_slope / max(abs(closes[-1]), 1.0) * 10000.0
        hh = sum(1 for i in range(max(1, len(cs) - 8), len(cs)) if highs[i] >= highs[i-1])
        hl = sum(1 for i in range(max(1, len(cs) - 8), len(cs)) if lows[i] >= lows[i-1])
        ll = sum(1 for i in range(max(1, len(cs) - 8), len(cs)) if lows[i] <= lows[i-1])
        lh = sum(1 for i in range(max(1, len(cs) - 8), len(cs)) if highs[i] <= highs[i-1])
        bullish = up_stack and rel_slope > 0
        bearish = down_stack and rel_slope < 0
        if not bullish and not bearish:
            direction = "NEUTRAL"
            score = clamp(abs(rel_slope) * 8.0 + 20.0, 0, 55)
        elif bullish:
            direction = "BULLISH"
            score = clamp(45 + abs(rel_slope) * 12 + (hh + hl) * 3, 0, 100)
        else:
            direction = "BEARISH"
            score = -clamp(45 + abs(rel_slope) * 12 + (ll + lh) * 3, 0, 100)
        conf = clamp(abs(score))
        return ScanSignal(
            signal_type="TREND_STRENGTH",
            instrument=instrument,
            timeframe=timeframe,
            direction=direction,
            confidence=conf,
            score=score,
            price_level=cs[-1].close,
            invalidation_level=em[-1] if direction != "NEUTRAL" else None,
            reasons=[
                f"EMA stack fast/mid/slow={round(ef[-1],2)}/{round(em[-1],2)}/{round(es[-1],2)}",
                f"relative slope={round(rel_slope,3)} bps-per-bar",
                f"structure hh={hh} hl={hl} lh={lh} ll={ll}",
            ],
            evidence={"ema_fast": ef[-1], "ema_mid": em[-1], "ema_slow": es[-1], "relative_slope": rel_slope, "hh": hh, "hl": hl, "lh": lh, "ll": ll},
        )
