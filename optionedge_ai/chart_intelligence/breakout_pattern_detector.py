from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
class BreakoutPatternDetector:
    def detect(self, timeframe: str, candles: List[Dict[str, Any]], sr: Dict[str, Any]) -> List[ChartPatternSignal]:
        if len(candles)<8: return []
        close=float(candles[-1]['close']); prev=float(candles[-2]['close'])
        hi=max(float(c['high']) for c in candles[-8:-1]); lo=min(float(c['low']) for c in candles[-8:-1])
        avg_rng=sum(float(c['high'])-float(c['low']) for c in candles[-10:])/min(len(candles),10)
        out=[]
        if close>hi and prev<=hi:
            out.append(ChartPatternSignal('Range Breakout','CLASSICAL',timeframe,'BULLISH',76,close,hi-avg_rng*0.45,close+avg_rng*1.6, reasons=['Close broke above recent range high']))
        if close<lo and prev>=lo:
            out.append(ChartPatternSignal('Range Breakdown','CLASSICAL',timeframe,'BEARISH',76,close,lo+avg_rng*0.45,close-avg_rng*1.6, reasons=['Close broke below recent range low']))
        # retest confirmation after recent break
        if len(candles)>=12:
            prev_hi=max(float(c['high']) for c in candles[-12:-4]); prev_lo=min(float(c['low']) for c in candles[-12:-4])
            recent_low=min(float(c['low']) for c in candles[-4:]); recent_high=max(float(c['high']) for c in candles[-4:])
            if close>prev_hi and recent_low<=prev_hi<=close:
                out.append(ChartPatternSignal('Retest Confirmation','MARKET_STRUCTURE',timeframe,'BULLISH',80,close,prev_hi-avg_rng*0.35,close+avg_rng*1.7, reasons=['Breakout level retested and held']))
            if close<prev_lo and recent_high>=prev_lo>=close:
                out.append(ChartPatternSignal('Retest Confirmation','MARKET_STRUCTURE',timeframe,'BEARISH',80,close,prev_lo+avg_rng*0.35,close-avg_rng*1.7, reasons=['Breakdown level retested and rejected']))
        # opening range breakout if first candles tagged not available, use first 15 bars proxy
        if len(candles)>=20:
            orh=max(float(c['high']) for c in candles[:15]); orl=min(float(c['low']) for c in candles[:15])
            if close>orh:
                out.append(ChartPatternSignal('Opening Range Breakout','MARKET_STRUCTURE',timeframe,'BULLISH',70,close,orh-avg_rng*0.5,close+avg_rng*1.4, reasons=['Price trading above opening range high']))
            if close<orl:
                out.append(ChartPatternSignal('Opening Range Breakdown','MARKET_STRUCTURE',timeframe,'BEARISH',70,close,orl+avg_rng*0.5,close-avg_rng*1.4, reasons=['Price trading below opening range low']))
        return out
