from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List
from .market_depth_analyzer import MarketDepthAnalyzer
from .aggressive_flow_estimator import AggressiveFlowEstimator
from .absorption_detector import AbsorptionDetector
from .delta_volume_proxy import DeltaVolumeProxy
from .liquidity_sweep_detector import LiquiditySweepDetector

@dataclass
class OrderFlowSnapshot:
    score: float
    bias: str
    depth_score: float
    aggressive_buy_score: float
    aggressive_sell_score: float
    delta_score: float
    absorption_side: str
    sweep_direction: str
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class OrderFlowEngine:
    def __init__(self):
        self.depth = MarketDepthAnalyzer(); self.flow = AggressiveFlowEstimator(); self.abs = AbsorptionDetector(); self.delta = DeltaVolumeProxy(); self.sweep = LiquiditySweepDetector()
    def snapshot(self, rows: List[Dict[str, Any]], candles: List[Dict[str, Any]], ticks: List[Dict[str, Any]] | None = None) -> OrderFlowSnapshot:
        ticks = ticks or candles
        d = self.depth.analyze(rows); f = self.flow.analyze(ticks); a = self.abs.detect(candles); dv = self.delta.compute(ticks); sw = self.sweep.detect(candles)
        score = round(d.depth_score*.20 + f.aggressive_buy_score*.18 + (100-f.aggressive_sell_score)*.12 + dv.delta_score*.25 + a.absorption_score*.10 + sw.score*.15, 2)
        bias = 'BULLISH' if score >= 58 else 'BEARISH' if score <= 42 else 'NEUTRAL'
        return OrderFlowSnapshot(score, bias, d.depth_score, f.aggressive_buy_score, f.aggressive_sell_score, dv.delta_score, a.absorption_side, sw.direction, d.reasons+f.reasons+a.reasons+sw.reasons, {'depth': d.__dict__, 'flow': f.__dict__, 'absorption': a.__dict__, 'delta': dv.__dict__, 'sweep': sw.__dict__})
