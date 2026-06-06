from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List
from .fii_dii_data_loader import FiiDiiRecord

@dataclass
class ParticipantOIContext:
    futures_bias: str = 'NEUTRAL'
    options_bias: str = 'NEUTRAL'
    institutional_pressure_score: float = 50.0
    long_short_proxy: float = 0.0
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class ParticipantOIAnalyzer:
    """Builds institutional positioning context from public participant-style OI data."""
    def analyze(self, record: FiiDiiRecord) -> ParticipantOIContext:
        reasons: List[str] = []
        fut = record.fii_index_futures_net
        opt = record.fii_index_options_net + record.proprietary_index_options_net - record.client_index_options_net * 0.25
        cash = record.fii_cash + record.dii_cash * 0.35
        pressure = 50.0
        if fut > 0:
            pressure += min(14, abs(fut) / 500.0); reasons.append('FII index futures net positive')
        elif fut < 0:
            pressure -= min(14, abs(fut) / 500.0); reasons.append('FII index futures net negative')
        if opt > 0:
            pressure += min(10, abs(opt) / 800.0); reasons.append('Index options participant pressure positive')
        elif opt < 0:
            pressure -= min(10, abs(opt) / 800.0); reasons.append('Index options participant pressure negative')
        if cash > 0:
            pressure += min(8, abs(cash) / 1000.0); reasons.append('Cash market institutional support')
        elif cash < 0:
            pressure -= min(8, abs(cash) / 1000.0); reasons.append('Cash market institutional drag')
        score = max(0.0, min(100.0, pressure))
        return ParticipantOIContext(
            futures_bias='BULLISH' if fut > 0 else 'BEARISH' if fut < 0 else 'NEUTRAL',
            options_bias='BULLISH' if opt > 0 else 'BEARISH' if opt < 0 else 'NEUTRAL',
            institutional_pressure_score=round(score, 2),
            long_short_proxy=round((fut + opt) / max(1.0, abs(fut) + abs(opt) + 1.0), 4),
            reasons=reasons or ['No participant positioning data available'],
            metadata={'record': record.__dict__},
        )
