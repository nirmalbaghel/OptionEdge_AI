from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal

class GapBehaviorAnalyzer:
    def analyze(self, timeframe:str, candles:List[Dict[str,Any]])->Dict[str,Any]:
        if len(candles)<2: return {'state':'NONE','score':0,'reasons':[]}
        prev_close=float(candles[-2]['close']); o=float(candles[-1]['open']); c=float(candles[-1]['close'])
        gap_pct=((o-prev_close)/prev_close*100.0) if prev_close else 0.0
        state='NONE'; direction='NEUTRAL'; score=0.0; reasons=[]
        if abs(gap_pct)>=0.15:
            direction='BULLISH' if gap_pct>0 else 'BEARISH'; state='GAP_UP' if gap_pct>0 else 'GAP_DOWN'; score=min(75.0,55.0+abs(gap_pct)*30)
            if (gap_pct>0 and c<o) or (gap_pct<0 and c>o):
                state += '_FADE'; direction='BEARISH' if gap_pct>0 else 'BULLISH'; score+=5; reasons.append('Opening gap is being faded')
            else:
                state += '_HOLD'; reasons.append('Opening gap is holding')
        return {'gap_pct':round(gap_pct,3),'state':state,'direction':direction,'score':score,'reasons':reasons}
    def signals(self, timeframe:str, candles:List[Dict[str,Any]])->List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles)
        if info['direction']!='NEUTRAL':
            return [ChartPatternSignal('Gap Behavior','PRICE_ACTION',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,reasons=info['reasons'],metadata=info)]
        return []
