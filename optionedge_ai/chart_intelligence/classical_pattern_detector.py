from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
class ClassicalPatternDetector:
    """Heuristic classical chart pattern detector. Conservative by design."""
    def detect(self, timeframe: str, candles: List[Dict[str, Any]]) -> List[ChartPatternSignal]:
        if len(candles)<24: return []
        out=[]; close=float(candles[-1]['close']); rng=self._avg_range(candles)
        highs=[float(c['high']) for c in candles[-24:]]; lows=[float(c['low']) for c in candles[-24:]]
        hi=max(highs); lo=min(lows); width=hi-lo
        tol=max(width*0.025, rng*0.4)
        # Double top/bottom proxy
        high_touches=sum(1 for h in highs if abs(h-hi)<=tol)
        low_touches=sum(1 for l in lows if abs(l-lo)<=tol)
        if high_touches>=2 and close < hi-rng:
            out.append(ChartPatternSignal('Double Top','CLASSICAL',timeframe,'BEARISH',66,close,hi,close-width*0.35, reasons=['Multiple resistance touches followed by rejection']))
        if low_touches>=2 and close > lo+rng:
            out.append(ChartPatternSignal('Double Bottom','CLASSICAL',timeframe,'BULLISH',66,close,lo,close+width*0.35, reasons=['Multiple support touches followed by bounce']))
        # Triangle/compression proxy
        first_high=max(highs[:12]); second_high=max(highs[12:]); first_low=min(lows[:12]); second_low=min(lows[12:])
        if second_high<first_high and second_low>first_low:
            out.append(ChartPatternSignal('Triangle','CLASSICAL',timeframe,'NEUTRAL',58,None,second_low,second_high, reasons=['Contracting highs and rising lows']))
        # Flag/pennant proxy after impulse
        impulse=abs(float(candles[-12]['close'])-float(candles[-24]['close']))
        consolidation=max(highs[-8:])-min(lows[-8:])
        if impulse>consolidation*1.8:
            direction='BULLISH' if float(candles[-12]['close'])>float(candles[-24]['close']) else 'BEARISH'
            name='Flag' if consolidation>rng*2 else 'Pennant'
            out.append(ChartPatternSignal(name,'CLASSICAL',timeframe,direction,60,close, min(lows[-8:]) if direction=='BULLISH' else max(highs[-8:]), close+(consolidation if direction=='BULLISH' else -consolidation), reasons=['Impulse followed by compact consolidation']))
        # Wedge proxy
        if second_high<first_high and second_low<first_low:
            out.append(ChartPatternSignal('Wedge','CLASSICAL',timeframe,'BEARISH',55,close,second_high,close-width*0.25, reasons=['Falling highs and falling lows wedge-like compression']))
        if second_high>first_high and second_low>first_low:
            out.append(ChartPatternSignal('Wedge','CLASSICAL',timeframe,'BULLISH',55,close,second_low,close+width*0.25, reasons=['Rising highs and rising lows wedge-like structure']))
        # Head and shoulders approximations using last 5 swing highs/lows
        swings=self._swings(candles[-36:]) if len(candles)>=36 else self._swings(candles)
        if len(swings['highs'])>=3:
            a,b,c=swings['highs'][-3:]
            if b[1]>a[1] and b[1]>c[1] and abs(a[1]-c[1])<=max(width*0.06,rng):
                out.append(ChartPatternSignal('Head and Shoulders','CLASSICAL',timeframe,'BEARISH',62,close,b[1],close-width*0.3, reasons=['Central swing high above two shoulders']))
        if len(swings['lows'])>=3:
            a,b,c=swings['lows'][-3:]
            if b[1]<a[1] and b[1]<c[1] and abs(a[1]-c[1])<=max(width*0.06,rng):
                out.append(ChartPatternSignal('Inverse Head and Shoulders','CLASSICAL',timeframe,'BULLISH',62,close,b[1],close+width*0.3, reasons=['Central swing low below two shoulders']))
        # Cup and handle rough bullish rounded recovery
        if len(candles)>=35:
            left=float(candles[-35]['close']); mid=min(float(c['low']) for c in candles[-30:-8]); right=float(candles[-8]['close']); handle_low=min(float(c['low']) for c in candles[-8:])
            if left>mid and right>mid and abs(left-right)<=max(width*0.12,rng*2) and handle_low>mid+(right-mid)*0.45:
                out.append(ChartPatternSignal('Cup and Handle','CLASSICAL',timeframe,'BULLISH',59,close,handle_low,close+width*0.25, reasons=['Rounded recovery with shallow handle pullback']))
        return out
    def _avg_range(self,candles): return sum(float(c['high'])-float(c['low']) for c in candles[-14:])/max(min(len(candles),14),1)
    def _swings(self,candles):
        highs=[]; lows=[]
        for i in range(2,len(candles)-2):
            h=float(candles[i]['high']); l=float(candles[i]['low'])
            if h>=max(float(candles[j]['high']) for j in range(i-2,i+3)): highs.append((i,h))
            if l<=min(float(candles[j]['low']) for j in range(i-2,i+3)): lows.append((i,l))
        return {'highs':highs,'lows':lows}
