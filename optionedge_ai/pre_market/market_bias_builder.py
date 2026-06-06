from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List

@dataclass
class MarketBiasSnapshot:
    opening_bias: str
    confidence: float
    allow_directional: bool
    allow_short_vol: bool
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class MarketBiasBuilder:
    def build(self, global_ctx, institutional_ctx, news) -> MarketBiasSnapshot:
        score = global_ctx.global_risk_score * .45 + institutional_ctx.score * .40 + news.event_score * .15
        bias = 'BULLISH' if score >= 58 else 'BEARISH' if score <= 42 else 'NEUTRAL'
        allow_short_vol = not news.high_impact_nearby and 35 <= global_ctx.global_risk_score <= 75
        allow_directional = bias != 'NEUTRAL' or global_ctx.trade_permission != 'BLOCK_HIGH_RISK'
        reasons = global_ctx.reasons + institutional_ctx.reasons + ([f'News event score {news.event_score:.1f}'])
        return MarketBiasSnapshot(bias, round(score,2), allow_directional, allow_short_vol, reasons, {'global': global_ctx.__dict__, 'institutional': institutional_ctx.__dict__})
