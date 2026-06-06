from __future__ import annotations
from dataclasses import dataclass
from typing import Any, Dict, List

@dataclass
class DeltaVolumeContext:
    delta_volume: float
    delta_score: float
    bias: str

class DeltaVolumeProxy:
    def compute(self, ticks: List[Dict[str, Any]]) -> DeltaVolumeContext:
        if len(ticks) < 2:
            return DeltaVolumeContext(0.0, 50.0, 'NEUTRAL')
        delta = 0.0; prev = float(ticks[0].get('last_price', ticks[0].get('close', 0)) or 0)
        for t in ticks[1:]:
            p = float(t.get('last_price', t.get('close', prev)) or prev); v = float(t.get('volume', t.get('last_traded_quantity', 1)) or 1)
            delta += v if p >= prev else -v; prev = p
        score = max(0.0, min(100.0, 50 + delta / max(1.0, abs(delta)) * min(35.0, abs(delta) / 1000.0))) if delta else 50.0
        return DeltaVolumeContext(round(delta, 2), round(score, 2), 'BULLISH' if delta > 0 else 'BEARISH' if delta < 0 else 'NEUTRAL')
