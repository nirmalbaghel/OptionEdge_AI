from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal

class WeakBreakoutClassifier:
    def analyze(self,timeframe:str,candles:List[Dict[str,Any]], sr_info:Dict[str,Any]|None=None, vol_info:Dict[str,Any]|None=None)->Dict[str,Any]:
        if len(candles)<10: return {'state':'UNKNOWN','score':0,'reasons':[]}
        close=float(candles[-1]['close']); prev_high=max(float(c['high']) for c in candles[-10:-1]); prev_low=min(float(c['low']) for c in candles[-10:-1])
        volume_confirmed=bool((vol_info or {}).get('confirmed',False)); direction='NEUTRAL'; state='NONE'; score=0; reasons=[]
        if close>prev_high:
            if not volume_confirmed: direction='BEARISH'; state='WEAK_UPSIDE_BREAKOUT'; score=62; reasons.append('Upside breakout without volume confirmation')
            else: direction='BULLISH'; state='CONFIRMED_UPSIDE_BREAKOUT'; score=68; reasons.append('Upside breakout with volume confirmation')
        elif close<prev_low:
            if not volume_confirmed: direction='BULLISH'; state='WEAK_DOWNSIDE_BREAKDOWN'; score=62; reasons.append('Downside breakdown without volume confirmation')
            else: direction='BEARISH'; state='CONFIRMED_DOWNSIDE_BREAKDOWN'; score=68; reasons.append('Downside breakdown with volume confirmation')
        return {'state':state,'direction':direction,'score':score,'volume_confirmed':volume_confirmed,'reasons':reasons}
    def signals(self,timeframe:str,candles:List[Dict[str,Any]],sr_info=None,vol_info=None)->List[ChartPatternSignal]:
        info=self.analyze(timeframe,candles,sr_info,vol_info)
        if info['direction']!='NEUTRAL':
            return [ChartPatternSignal(info['state'].replace('_',' ').title(),'PRICE_ACTION',timeframe,info['direction'],info['score'],candles[-1]['close'],None,None,volume_confirmed=info['volume_confirmed'],reasons=info['reasons'],metadata=info)]
        return []
