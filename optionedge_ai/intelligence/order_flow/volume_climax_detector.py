from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get, avg, rng, close_location

@dataclass
class VolumeClimaxResult:
    volume_climax_status: str
    climax_ratio: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class VolumeClimaxDetector:
    def __init__(self, climax_volume_mult: float = 2.6) -> None: self.climax_volume_mult = climax_volume_mult
    def evaluate(self, candles: list[dict[str, Any]] | None = None) -> VolumeClimaxResult:
        candles = candles or []
        if len(candles) < 6:
            return VolumeClimaxResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need at least 6 candles for climax/exhaustion"])
        latest = candles[-1]
        base = avg([sf(get(c, "volume", "vol")) for c in candles[:-1][-20:]])
        vol = sf(get(latest, "volume", "vol"))
        if base <= 0 or vol <= 0:
            return VolumeClimaxResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Volume missing; no climax fabricated"])
        ratio = vol / base
        loc = close_location(latest)
        if ratio >= self.climax_volume_mult and (loc <= 0.25 or loc >= 0.75):
            impact = "EXIT_ESCALATE_OR_REDUCE_CHASE"
            return VolumeClimaxResult("VOLUME_CLIMAX_EXHAUSTION_RISK", round(ratio,3), "OK", impact, [f"Climax volume ratio={ratio:.2f}; separate from fresh participation"])
        return VolumeClimaxResult("NO_VOLUME_CLIMAX", round(ratio,3), "OK", "NEUTRAL", [f"No volume climax; ratio={ratio:.2f}"])
