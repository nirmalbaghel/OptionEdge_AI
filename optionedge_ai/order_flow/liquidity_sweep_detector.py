from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List

@dataclass
class SweepContext:
    sweep_detected: bool
    direction: str = 'NONE'
    score: float = 0.0
    reasons: List[str] = field(default_factory=list)

class LiquiditySweepDetector:
    def detect(self, candles: List[Dict[str, Any]]) -> SweepContext:
        if len(candles) < 12:
            return SweepContext(False, reasons=['Insufficient candles'])
        prev_high = max(float(c.get('high', 0)) for c in candles[-12:-1]); prev_low = min(float(c.get('low', 0)) for c in candles[-12:-1])
        last = candles[-1]; h=float(last.get('high',0)); l=float(last.get('low',0)); c=float(last.get('close',0))
        if h > prev_high and c < prev_high:
            return SweepContext(True, 'UPSIDE_SWEEP_REJECTION', 76.0, ['High sweep failed and closed back below prior range'])
        if l < prev_low and c > prev_low:
            return SweepContext(True, 'DOWNSIDE_SWEEP_REJECTION', 76.0, ['Low sweep failed and closed back above prior range'])
        return SweepContext(False, 'NONE', 40.0, ['No liquidity sweep'])
