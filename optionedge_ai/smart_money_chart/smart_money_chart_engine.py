from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal
from .order_block_detector import OrderBlockDetector
from .fair_value_gap_detector import FairValueGapDetector
from .liquidity_pool_detector import LiquidityPoolDetector
from .choch_mss_detector import ChochMssDetector
from .premium_discount_zone import PremiumDiscountZone
from .inducement_detector import InducementDetector
from .displacement_candle_detector import DisplacementCandleDetector
from .accumulation_distribution_detector import AccumulationDistributionDetector
from .stop_hunt_detector import StopHuntDetector

class SmartMoneyChartEngine:
    """Level-3 Smart Money Chart Intelligence.

    Default design is BALANCED: confirmation, score adjustment, trap detection,
    invalidation helper and risk modifier. Hard reject is a high-confidence flag
    only; final rejection remains in the shared decision/eligibility pipeline.
    """
    def __init__(self, config:Dict[str,Any]|None=None):
        self.config=config or {}; self.ob=OrderBlockDetector(); self.fvg=FairValueGapDetector(); self.pool=LiquidityPoolDetector(); self.choch=ChochMssDetector(); self.pd=PremiumDiscountZone(); self.ind=InducementDetector(); self.disp=DisplacementCandleDetector(); self.ad=AccumulationDistributionDetector(); self.stop=StopHuntDetector()
    def analyze(self, mtf_candles:Dict[str,List[Dict[str,Any]]]) -> Dict[str,Any]:
        if not self.config.get('enabled', True):
            return {'enabled':False,'direction':'NEUTRAL','score':50,'confidence':0,'events':[],'reasons':['SMC disabled']}
        mode=str(self.config.get('mode','BALANCED')).upper(); hard_min=float(self.config.get('min_confidence_for_hard_reject',75))
        events=[]; by_tf={}; zones={}; acc={}
        for tf,candles in mtf_candles.items():
            if len(candles)<10: continue
            tf_events=[]
            for detector in (self.ob,self.fvg,self.pool,self.choch,self.ind,self.disp,self.stop):
                try: tf_events.extend(detector.detect(tf,candles))
                except Exception as exc: tf_events.append({'type':'SMC_DETECTOR_WARNING','timeframe':tf,'confidence':0,'reason':repr(exc)})
            by_tf[tf]=tf_events; events.extend(tf_events)
            zones[tf]=self.pd.analyze(tf,candles); acc[tf]=self.ad.detect(tf,candles)
        bull=sum(float(e.get('confidence',0)) for e in events if str(e.get('direction','')).upper()=='BULLISH' or str(e.get('type','')).startswith(('BULLISH','SELL_SIDE')))
        bear=sum(float(e.get('confidence',0)) for e in events if str(e.get('direction','')).upper()=='BEARISH' or str(e.get('type','')).startswith(('BEARISH','BUY_SIDE')))
        direction='BULLISH' if bull>bear*1.15 else 'BEARISH' if bear>bull*1.15 else 'NEUTRAL'
        total=max(bull+bear,1.0); confidence=round(50+abs(bull-bear)/total*50,2) if events else 50.0
        score=max(0,min(100,confidence))
        reasons=[f'SMC direction {direction}; bull={bull:.1f}, bear={bear:.1f}, events={len(events)}']
        # Major conflict flag: CHoCH/MSS + stop hunt/sweep + displacement in same direction.
        types=' '.join(str(e.get('type','')) for e in events)
        bearish_major=('BEARISH_MSS' in types or 'BEARISH_CHOCH' in types) and ('BUY_SIDE_STOP_HUNT' in types or 'BUY_SIDE_INDUCEMENT' in types or 'BEARISH_DISPLACEMENT' in types)
        bullish_major=('BULLISH_MSS' in types or 'BULLISH_CHOCH' in types) and ('SELL_SIDE_STOP_HUNT' in types or 'SELL_SIDE_INDUCEMENT' in types or 'BULLISH_DISPLACEMENT' in types)
        hard_reject_flag=bool(self.config.get('hard_reject_on_major_conflict', True)) and confidence>=hard_min and (bearish_major or bullish_major)
        adjustment=0.0
        if direction!='NEUTRAL': adjustment=(confidence-50)/5.0
        if mode=='CONFIRMATION_ONLY': adjustment=max(min(adjustment,5),-5); hard_reject_flag=False
        elif mode=='STRICT' and hard_reject_flag: adjustment-=18
        else: adjustment=max(min(adjustment,12),-12)
        return {'enabled':True,'mode':mode,'direction':direction,'score':round(score,2),'confidence':confidence,'adjustment':round(adjustment,2),'hard_reject_flag':hard_reject_flag,'major_conflict_direction':'BEARISH' if bearish_major else 'BULLISH' if bullish_major else 'NONE','events':events[-60:],'events_by_timeframe':by_tf,'premium_discount':zones,'accumulation_distribution':acc,'reasons':reasons}
    def signals(self, smc:Dict[str,Any]) -> List[ChartPatternSignal]:
        out=[]
        for e in smc.get('events',[])[:40]:
            direction=str(e.get('direction') or ('BULLISH' if str(e.get('type','')).startswith(('BULLISH','SELL_SIDE')) else 'BEARISH' if str(e.get('type','')).startswith(('BEARISH','BUY_SIDE')) else 'NEUTRAL'))
            out.append(ChartPatternSignal(str(e.get('type','SMC_EVENT')).replace('_',' ').title(),'SMART_MONEY',str(e.get('timeframe','')),direction,float(e.get('confidence',50)),e.get('level'),e.get('low'),e.get('high'),reasons=[str(e.get('reason',''))],metadata=e))
        return out
