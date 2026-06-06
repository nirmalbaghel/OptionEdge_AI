from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get, avg, rng

@dataclass
class VolumeDryupResult:
    volume_dryup_status: str
    dryup_ratio: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class VolumeDryupDetector:
    def __init__(self, dryup_mult: float = 0.65) -> None: self.dryup_mult = dryup_mult
    def evaluate(self, candles: list[dict[str, Any]] | None = None) -> VolumeDryupResult:
        candles = candles or []
        if len(candles) < 5:
            return VolumeDryupResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need at least 5 candles for dry-up detection"])
        latest = candles[-1]
        base = avg([sf(get(c, "volume", "vol")) for c in candles[:-1][-20:]])
        v = sf(get(latest, "volume", "vol"))
        if base <= 0 or v <= 0:
            return VolumeDryupResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Volume fields missing; no dry-up state fabricated"])
        ratio = v / base
        small_range = rng(latest) <= max(avg([rng(c) for c in candles[:-1][-10:]]) * 0.75, 0.01)
        if ratio <= self.dryup_mult and small_range:
            return VolumeDryupResult("VOLUME_DRY_UP", round(ratio,3), "OK", "WAIT_OR_PRE_BREAKOUT_COMPRESSION", [f"Pullback/compression dry-up detected ratio={ratio:.2f}"])
        return VolumeDryupResult("NO_DRY_UP", round(ratio,3), "OK", "NEUTRAL", [f"No dry-up; volume ratio={ratio:.2f}"])
