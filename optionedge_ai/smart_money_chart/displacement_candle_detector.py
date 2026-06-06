from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.chart_intelligence.indicator_math import atr

class DisplacementCandleDetector:
    def detect(self,timeframe:str,candles:List[Dict[str,Any]])->List[Dict[str,Any]]:
        if len(candles)<15: return []
        last=candles[-1]; a=atr(candles,14) or (float(last['high'])-float(last['low']))
        body=abs(float(last['close'])-float(last['open']))
        direction='BULLISH' if float(last['close'])>float(last['open']) else 'BEARISH'
        if body > a*0.9:
            return [{'type':f'{direction}_DISPLACEMENT','timeframe':timeframe,'direction':direction,'confidence':74,'level':float(last['close']),'reason':'Large displacement body relative to ATR'}]
        return []
