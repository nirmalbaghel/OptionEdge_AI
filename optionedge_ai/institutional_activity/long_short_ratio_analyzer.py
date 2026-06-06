from __future__ import annotations
from dataclasses import dataclass, field
from typing import List
from .participant_oi_analyzer import ParticipantOIContext

@dataclass
class LongShortRatioContext:
    ratio_score: float
    squeeze_risk: str
    direction_bias: str
    reasons: List[str] = field(default_factory=list)

class LongShortRatioAnalyzer:
    def analyze(self, ctx: ParticipantOIContext) -> LongShortRatioContext:
        proxy = ctx.long_short_proxy
        if proxy > 0.35:
            return LongShortRatioContext(72.0, 'SHORT_SQUEEZE_POSSIBLE_ON_PULLBACKS', 'BULLISH', ['Long-short proxy strongly positive'])
        if proxy < -0.35:
            return LongShortRatioContext(28.0, 'LONG_UNWINDING_RISK', 'BEARISH', ['Long-short proxy strongly negative'])
        return LongShortRatioContext(50.0 + proxy * 35.0, 'NORMAL', 'NEUTRAL', ['Long-short proxy balanced'])
