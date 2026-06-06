from __future__ import annotations
from datetime import datetime, timedelta
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple
from .reliability_models import DataQualityEvent, DataReliabilitySnapshot

def _dt(v: Any):
    if isinstance(v, datetime): return v
    try: return datetime.fromisoformat(str(v).replace('Z','+00:00').split('+')[0])
    except Exception: return None

def _f(v: Any, d=0.0):
    try: return float(v)
    except Exception: return d

class MarketDataQualityGuard:
    """Detects missing candles, stale ticks, duplicate ticks and abnormal OHLC."""
    def __init__(self, stale_seconds: int = 75) -> None:
        self.stale_seconds=stale_seconds

    def inspect_candles(self, instrument: str, timeframe: str, candles: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        rows=list(candles or []); events: List[DataQualityEvent]=[]
        tf_sec=self._tf_seconds(timeframe); seen: Set[Tuple[str,float,float,float,float]]=set(); dup=0; missing=0
        parsed=[]
        for r in rows:
            ts=_dt(r.get('timestamp') or r.get('date') or r.get('datetime') or r.get('time'))
            if not ts: continue
            key=(ts.isoformat(),_f(r.get('open')),_f(r.get('high')),_f(r.get('low')),_f(r.get('close')))
            if key in seen: dup+=1
            seen.add(key); parsed.append((ts,r))
            if _f(r.get('high')) < max(_f(r.get('open')),_f(r.get('close'))) or _f(r.get('low')) > min(_f(r.get('open')),_f(r.get('close'))):
                events.append(self._event(instrument,'BAD_OHLC','ERROR','Candle high/low is inconsistent with open/close.',actual=r,action='BLOCK_LIVE_IF_RECENT'))
        parsed.sort(key=lambda x:x[0])
        for (a,_),(b,__) in zip(parsed, parsed[1:]):
            gap=(b-a).total_seconds()
            if tf_sec and gap > tf_sec*1.5: missing += int(round(gap/tf_sec))-1
        stale=0
        if parsed and (datetime.now()-parsed[-1][0]).total_seconds() > self.stale_seconds:
            stale=1; events.append(self._event(instrument,'STALE_CANDLE','WARNING','Latest candle is stale; avoid new live entry until feed updates.',actual=parsed[-1][0].isoformat(),action='WAIT'))
        if dup: events.append(self._event(instrument,'DUPLICATE_TICKS','WARNING',f'{dup} duplicate candle/tick rows detected.',actual=dup,action='DEDUP'))
        if missing: events.append(self._event(instrument,'MISSING_CANDLES','WARNING',f'{missing} missing candles detected.',actual=missing,action='REPLAY_OR_WAIT'))
        score=max(0,100 - missing*8 - dup*3 - stale*25 - sum(20 for e in events if e.severity=='ERROR'))
        snap=DataReliabilitySnapshot(datetime.now().isoformat(timespec='seconds'),instrument,score,missing,stale,dup,0,0,0,'OK' if score>=80 else 'DEGRADED',[e.message for e in events])
        return {'snapshot':snap.to_dict(),'events':[e.to_dict() for e in events],'approved_for_live_entry':score>=75 and not any(e.severity=='ERROR' for e in events)}

    def inspect_option_book(self, instrument: str, rows: Iterable[Dict[str,Any]]) -> Dict[str,Any]:
        events=[]; bad_spread=0; stale=0; count=0
        for r in rows or []:
            count+=1; bid=_f(r.get('bid')); ask=_f(r.get('ask')); close=_f(r.get('close'))
            if ask>0 and bid>0 and close>0 and (ask-bid)/close > 0.08: bad_spread+=1
            ts=_dt(r.get('timestamp') or r.get('date'))
            if ts and (datetime.now()-ts).total_seconds() > self.stale_seconds: stale+=1
        if bad_spread: events.append(self._event(instrument,'WIDE_BID_ASK','WARNING',f'{bad_spread} option rows have wide bid/ask spread.',actual=bad_spread,action='AVOID_ILLIQUID_STRIKES'))
        if stale: events.append(self._event(instrument,'STALE_OPTION_PREMIUM','WARNING',f'{stale} option premium rows are stale.',actual=stale,action='WAIT'))
        score=max(0,100-bad_spread*5-stale*10)
        return {'health_score':score,'events':[e.to_dict() for e in events],'rows':count,'approved_for_replay':count>0 and score>=60}

    def _tf_seconds(self,tf:str)->int:
        s=str(tf).lower().strip();
        try: return int(s[:-1])*60 if s.endswith('m') else int(s)
        except Exception: return 60
    def _event(self,instrument,cat,sev,msg,expected=None,actual=None,action='MONITOR'):
        return DataQualityEvent(datetime.now().isoformat(timespec='seconds'),instrument,cat,sev,msg,expected,actual,action)
