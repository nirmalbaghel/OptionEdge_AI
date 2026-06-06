from __future__ import annotations
from typing import Any, Dict, List, Tuple
from optionedge_ai.contracts.models import ChartPatternSignal

class TrendStructureAnalyzer:
    def analyze(self, timeframe: str, candles: List[Dict[str, Any]]) -> List[ChartPatternSignal]:
        if len(candles) < 12: return []
        swings = self._swings(candles)
        out=[]
        if len(swings['highs'])>=2 and len(swings['lows'])>=2:
            h1,h2=swings['highs'][-2][1],swings['highs'][-1][1]; l1,l2=swings['lows'][-2][1],swings['lows'][-1][1]
            close=float(candles[-1]['close'])
            avg_rng=self._avg_range(candles)
            if h2>h1 and l2>l1:
                out.append(ChartPatternSignal('Higher High / Higher Low','MARKET_STRUCTURE',timeframe,'BULLISH',74,close,l2,close+avg_rng*1.5, reasons=['Recent swing high and low are rising']))
            if h2<h1 and l2<l1:
                out.append(ChartPatternSignal('Lower High / Lower Low','MARKET_STRUCTURE',timeframe,'BEARISH',74,close,h2,close-avg_rng*1.5, reasons=['Recent swing high and low are falling']))
            prev_high=max(x[1] for x in swings['highs'][:-1]) if len(swings['highs'])>1 else h1
            prev_low=min(x[1] for x in swings['lows'][:-1]) if len(swings['lows'])>1 else l1
            if close>prev_high:
                out.append(ChartPatternSignal('Break of Structure','MARKET_STRUCTURE',timeframe,'BULLISH',78,close,prev_high-avg_rng*0.35,close+avg_rng*1.8, reasons=['Close broke above prior swing structure']))
            if close<prev_low:
                out.append(ChartPatternSignal('Break of Structure','MARKET_STRUCTURE',timeframe,'BEARISH',78,close,prev_low+avg_rng*0.35,close-avg_rng*1.8, reasons=['Close broke below prior swing structure']))
            # liquidity sweep failed breakout
            hi=max(float(c['high']) for c in candles[-10:-1]); lo=min(float(c['low']) for c in candles[-10:-1])
            last=candles[-1]
            if float(last['high'])>hi and close<hi:
                out.append(ChartPatternSignal('Liquidity Sweep','MARKET_STRUCTURE',timeframe,'BEARISH',73,close,float(last['high']),lo, reasons=['High swept prior liquidity but close failed back below level']))
            if float(last['low'])<lo and close>lo:
                out.append(ChartPatternSignal('Liquidity Sweep','MARKET_STRUCTURE',timeframe,'BULLISH',73,close,float(last['low']),hi, reasons=['Low swept prior liquidity but close reclaimed level']))
        return out
    def _swings(self,candles):
        highs=[]; lows=[]
        for i in range(2,len(candles)-2):
            h=float(candles[i]['high']); l=float(candles[i]['low'])
            if h>=max(float(candles[j]['high']) for j in range(i-2,i+3)): highs.append((i,h))
            if l<=min(float(candles[j]['low']) for j in range(i-2,i+3)): lows.append((i,l))
        return {'highs':highs,'lows':lows}
    def _avg_range(self,candles):
        return sum(float(c['high'])-float(c['low']) for c in candles[-14:])/max(min(len(candles),14),1)
