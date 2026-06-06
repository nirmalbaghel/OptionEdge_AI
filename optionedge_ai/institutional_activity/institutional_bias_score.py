from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List
from .fii_dii_data_loader import FiiDiiDataLoader
from .participant_oi_analyzer import ParticipantOIAnalyzer
from .long_short_ratio_analyzer import LongShortRatioAnalyzer

@dataclass
class InstitutionalActivitySnapshot:
    bias: str
    score: float
    futures_bias: str
    options_bias: str
    squeeze_risk: str
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class InstitutionalBiasEngine:
    def __init__(self, cash_path: str | None = None, derivatives_path: str | None = None):
        self.loader = FiiDiiDataLoader(cash_path, derivatives_path)
        self.participants = ParticipantOIAnalyzer()
        self.ls = LongShortRatioAnalyzer()

    def snapshot(self) -> InstitutionalActivitySnapshot:
        record = self.loader.load_latest()
        pctx = self.participants.analyze(record)
        ls = self.ls.analyze(pctx)
        score = round((pctx.institutional_pressure_score * 0.70 + ls.ratio_score * 0.30), 2)
        bias = 'BULLISH' if score >= 58 else 'BEARISH' if score <= 42 else 'NEUTRAL'
        return InstitutionalActivitySnapshot(
            bias=bias,
            score=score,
            futures_bias=pctx.futures_bias,
            options_bias=pctx.options_bias,
            squeeze_risk=ls.squeeze_risk,
            reasons=pctx.reasons + ls.reasons,
            metadata={'participant_context': pctx.__dict__, 'long_short_context': ls.__dict__},
        )
