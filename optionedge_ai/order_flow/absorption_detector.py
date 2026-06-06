from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Dict, Any

@dataclass
class AbsorptionContext:
    absorption_side: str = 'NONE'
    absorption_score: float = 0.0
    reasons: List[str] = field(default_factory=list)

class AbsorptionDetector:
    def detect(self, candles: List[Dict[str, Any]]) -> AbsorptionContext:
        if len(candles) < 5:
            return AbsorptionContext('NONE', 0, ['Insufficient candles'])
        recent = candles[-5:]
        ranges = [max(1e-6, float(c.get('high', 0))-float(c.get('low', 0))) for c in recent]
        vols = [float(c.get('volume', 0) or 0) for c in recent]
        avg_range = sum(ranges)/len(ranges); avg_vol = sum(vols)/max(1, len(vols))
        last = recent[-1]; body = abs(float(last.get('close', 0))-float(last.get('open', 0)))
        if vols[-1] > avg_vol * 1.6 and ranges[-1] < avg_range * .75:
            close_pos = (float(last.get('close',0))-float(last.get('low',0))) / max(1e-6, ranges[-1])
            side = 'SELL_ABSORPTION' if close_pos > .65 else 'BUY_ABSORPTION' if close_pos < .35 else 'TWO_WAY_ABSORPTION'
            return AbsorptionContext(side, 72.0, ['High volume with compressed range suggests absorption'])
        return AbsorptionContext('NONE', 35.0, ['No clear absorption'])
