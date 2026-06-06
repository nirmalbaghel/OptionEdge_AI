from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get, avg, rng

@dataclass
class VolumeConfirmationResult:
    volume_expansion_status: str
    relative_volume: float
    breakout_volume_quality: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class VolumeConfirmationEngine:
    def __init__(self, expansion_mult: float = 1.5, low_volume_penalty: float = 16.0) -> None:
        self.expansion_mult = expansion_mult
        self.low_volume_penalty = low_volume_penalty
    def evaluate(self, candles: list[dict[str, Any]] | None = None) -> VolumeConfirmationResult:
        candles = candles or []
        if len(candles) < 4:
            return VolumeConfirmationResult("INSUFFICIENT_DATA", 0.0, "UNKNOWN", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need at least 4 candles for relative volume confirmation"])
        latest = candles[-1]
        volumes = [sf(get(c, "volume", "vol")) for c in candles[:-1][-20:]]
        base = avg(volumes)
        v = sf(get(latest, "volume", "vol"))
        if base <= 0 or v <= 0:
            return VolumeConfirmationResult("INSUFFICIENT_DATA", 0.0, "UNKNOWN", 0.0, "INSUFFICIENT", "NEUTRAL", ["Volume fields missing; no volume confirmation fabricated"])
        rel = v / base
        candle_range = rng(latest)
        avg_range = avg([rng(c) for c in candles[:-1][-20:]])
        expansion = rel >= self.expansion_mult and candle_range >= avg_range * 0.8
        if expansion:
            status, quality, impact, conf = "VOLUME_EXPANSION", "CONFIRMED", "BOOST", min(92.0, 55 + rel * 14)
        elif rel < 0.75:
            status, quality, impact, conf = "LOW_VOLUME_BREAKOUT_WARNING", "WEAK", "REDUCE", max(20.0, 48 - self.low_volume_penalty)
        else:
            status, quality, impact, conf = "NORMAL_VOLUME", "NEUTRAL", "NEUTRAL", 55.0
        return VolumeConfirmationResult(status, round(rel, 3), quality, round(conf, 2), "OK", impact, [f"Relative volume={rel:.2f} against recent baseline={base:.2f}"])
