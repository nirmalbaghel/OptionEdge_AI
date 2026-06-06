from __future__ import annotations

from typing import Any, Iterable, Optional
from optionedge_ai.common.numerics import clamp, safe_float
from .scan_models import Candle, ScanSignal


class GapOrbCprScanner:
    """Gap, opening-range breakout and CPR/pivot context scanner."""

    def __init__(self, orb_candles: int = 3, gap_threshold_pct: float = 0.25):
        self.orb_candles = orb_candles
        self.gap_threshold_pct = gap_threshold_pct

    def scan(self, instrument: str, timeframe: str, candles: Iterable[Any], previous_day: Optional[dict] = None) -> Optional[ScanSignal]:
        cs = [Candle.from_any(c) for c in candles]
        if len(cs) < max(4, self.orb_candles + 1):
            return None
        last = cs[-1]
        signals = []
        if previous_day:
            prev_close = safe_float(previous_day.get("close") or previous_day.get("prev_close"))
            if prev_close > 0:
                gap_pct = (cs[0].open - prev_close) / prev_close * 100.0
                if abs(gap_pct) >= self.gap_threshold_pct:
                    held = last.close >= cs[0].open if gap_pct > 0 else last.close <= cs[0].open
                    direction = "BULLISH" if gap_pct > 0 and held else "BEARISH" if gap_pct < 0 and held else ("BEARISH" if gap_pct > 0 else "BULLISH")
                    score = clamp(50 + abs(gap_pct) * 20) * (1 if direction == "BULLISH" else -1)
                    signals.append(("GAP_CONTINUATION" if held else "GAP_FADE", direction, score, f"gap_pct={round(gap_pct,2)} held={held}"))
        opening = cs[: self.orb_candles]
        orb_high = max(c.high for c in opening)
        orb_low = min(c.low for c in opening)
        if last.close > orb_high:
            signals.append(("OPENING_RANGE_BREAKOUT", "BULLISH", 72, f"close above ORB high {round(orb_high,2)}"))
        elif last.close < orb_low:
            signals.append(("OPENING_RANGE_BREAKOUT", "BEARISH", -72, f"close below ORB low {round(orb_low,2)}"))
        if not signals:
            return None
        kind, direction, score, reason = sorted(signals, key=lambda x: abs(x[2]), reverse=True)[0]
        return ScanSignal(
            signal_type=kind,
            instrument=instrument,
            timeframe=timeframe,
            direction=direction,
            confidence=clamp(abs(score)),
            score=score,
            price_level=last.close,
            invalidation_level=orb_low if direction == "BULLISH" else orb_high,
            reasons=[reason],
            evidence={"orb_high": orb_high, "orb_low": orb_low},
        )

    detect = scan
