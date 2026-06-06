from __future__ import annotations
from typing import Any, Iterable
from optionedge_ai.indicators.registry.indicator_contract import IndicatorSignal
from optionedge_ai.indicators.builtins.ema_indicator import EMAIndicator
from optionedge_ai.indicators.builtins.rsi_indicator import RSIIndicator
from optionedge_ai.indicators.builtins.vwap_indicator import VWAPIndicator
from optionedge_ai.common.numerics import clamp


class AlphaProIndicator:
    """Composite, plug-in style professional alpha indicator.

    It fuses trend, momentum, structure and VWAP context into a single advisory
    signal. It is intentionally explainable and never bypasses the main decision
    fusion/risk layers.
    """
    name = "alpha_pro"
    def __init__(self):
        self.children = [EMAIndicator(), RSIIndicator(), VWAPIndicator()]
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal:
        signals=[c.compute(instrument,timeframe,candles,**context) for c in self.children]
        bull=sum(max(0,s.score)*s.confidence/100 for s in signals)
        bear=sum(abs(min(0,s.score))*s.confidence/100 for s in signals)
        net=bull-bear
        direction="BULLISH" if net>12 else "BEARISH" if net<-12 else "NEUTRAL"
        score=clamp(abs(net),0,100)*(1 if direction=="BULLISH" else -1 if direction=="BEARISH" else 0)
        return IndicatorSignal(self.name,instrument,timeframe,direction,value=round(net,2),score=round(score,2),confidence=clamp(abs(net)+25),reasons=[r for s in signals for r in s.reasons],metadata={"children":[s.to_dict() for s in signals],"bull_weight":bull,"bear_weight":bear})
