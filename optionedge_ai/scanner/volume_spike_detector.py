from __future__ import annotations

from typing import Any, Iterable, Optional
from optionedge_ai.common.numerics import clamp, rolling_mean, safe_float, zscore
from .scan_models import Candle, ScanSignal


class VolumeSpikeDetector:
    def __init__(self, lookback: int = 30, min_zscore: float = 1.2):
        self.lookback = lookback
        self.min_zscore = min_zscore

    def detect(self, instrument: str, timeframe: str, candles: Iterable[Any]) -> Optional[ScanSignal]:
        cs = [Candle.from_any(c) for c in candles]
        if len(cs) < 12:
            return None
        volumes = [c.volume for c in cs]
        recent = volumes[-min(self.lookback, len(volumes)):]
        zv = zscore(volumes[-1], recent)
        avg = sum(recent[:-1] or recent) / max(len(recent[:-1] or recent), 1)
        ratio = volumes[-1] / max(avg, 1.0)
        if zv < self.min_zscore and ratio < 1.6:
            return None
        last = cs[-1]
        direction = "BULLISH" if last.close > last.open else "BEARISH" if last.close < last.open else "NEUTRAL"
        score = clamp(42 + zv * 12 + ratio * 8)
        if direction == "BEARISH":
            score = -score
        return ScanSignal(
            signal_type="VOLUME_SPIKE",
            instrument=instrument,
            timeframe=timeframe,
            direction=direction,
            confidence=clamp(abs(score)),
            score=score,
            price_level=last.close,
            reasons=[f"volume spike ratio={round(ratio,2)} z={round(zv,2)}", f"last candle direction={direction}"],
            evidence={"volume": volumes[-1], "avg_volume": avg, "volume_ratio": ratio, "volume_zscore": zv},
        )
