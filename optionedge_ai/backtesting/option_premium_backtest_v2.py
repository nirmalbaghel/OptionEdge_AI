from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any, Dict, Iterable, List, Optional
from .real_option_premium_replay_engine import RealOptionPremiumReplayEngine, OptionReplayCosts

def _f(x,d=0.0):
    try: return float(x)
    except Exception: return d

@dataclass
class OptionBacktestQuality:
    tradingsymbol: str
    liquidity_score: int
    avg_spread_pct: float
    rows: int
    verdict: str
    def to_dict(self): return asdict(self)

class OptionPremiumBacktestV2:
    """Premium replay wrapper with liquidity, spread, slippage and fill realism."""
    def __init__(self, historical_dir:str='data/historical') -> None:
        self.engine=RealOptionPremiumReplayEngine(historical_dir=historical_dir)
    def run(self, instrument:str, date:str, planned_trades:Iterable[Dict[str,Any]], *, slippage_bps:float=8, brokerage_per_order:float=20, exchange_and_tax_bps:float=3.5, partial_fill_ratio:float=1.0)->Dict[str,Any]:
        trades=[]
        for t in planned_trades or []:
            tt=dict(t); legs=[]
            for leg in tt.get('legs') or ([] if not tt.get('tradingsymbol') else [{'tradingsymbol':tt.get('tradingsymbol'),'side':tt.get('side','BUY'),'qty':tt.get('quantity',1)}]):
                l=dict(leg); qty=max(1,int(_f(l.get('qty') or l.get('quantity') or 1,1)*max(0,min(1,partial_fill_ratio))))
                l['qty']=qty; legs.append(l)
            tt['legs']=legs; trades.append(tt)
        payload=self.engine.replay_trades(instrument=instrument,date=date,planned_trades=trades,costs=OptionReplayCosts(brokerage_per_order,slippage_bps,exchange_and_tax_bps))
        payload['simulation']={'bid_ask_spread_simulation':True,'slippage_bps':slippage_bps,'brokerage_per_order':brokerage_per_order,'exchange_and_tax_bps':exchange_and_tax_bps,'partial_fill_ratio':partial_fill_ratio,'entry_exit_price':'bid/ask adjusted with slippage'}
        payload['liquidity_quality']=self.liquidity_quality(instrument,date)
        return payload
    def liquidity_quality(self,instrument:str,date:str)->List[Dict[str,Any]]:
        book,_,_=self.engine.load_premium_book(instrument,date); out=[]
        for symbol,rows in book.items():
            spreads=[]
            for r in rows:
                bid=_f(r.get('bid')); ask=_f(r.get('ask')); close=_f(r.get('close'))
                if bid>0 and ask>0 and close>0: spreads.append((ask-bid)/close*100)
            avg=sum(spreads)/len(spreads) if spreads else 0.0
            score=max(0,min(100,100-int(avg*10)-max(0,20-len(rows))))
            verdict='GOOD' if score>=75 else 'AVOID' if score<50 else 'OK_WITH_CAUTION'
            out.append(OptionBacktestQuality(symbol,score,round(avg,2),len(rows),verdict).to_dict())
        return sorted(out,key=lambda x:-x['liquidity_score'])
