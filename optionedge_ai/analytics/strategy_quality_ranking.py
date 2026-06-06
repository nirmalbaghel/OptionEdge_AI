from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable, List

def _f(x,d=0.0):
    try: return float(x)
    except Exception: return d

class StrategyQualityRanking:
    def rank(self, trades: Iterable[Dict[str,Any]], candidates: Iterable[Dict[str,Any]] = (), small_capital: bool = True)->Dict[str,Any]:
        by=defaultdict(list)
        for t in trades or []:
            by[str(t.get('strategy') or t.get('selected_strategy') or 'UNKNOWN')].append(_f(t.get('net_pnl') or t.get('pnl')))
        rows=[]
        for s,vals in by.items():
            wins=sum(1 for v in vals if v>0); losses=sum(1 for v in vals if v<0); net=sum(vals)
            pf=round(sum(v for v in vals if v>0)/abs(sum(v for v in vals if v<0)),2) if losses else (999.0 if wins else 0.0)
            suitability='GOOD_FOR_SMALL_CAPITAL' if small_capital and any(x in s.lower() for x in ('spread','defined','bull_call','bear_put','bull_put','bear_call')) else 'REVIEW'
            rows.append({'strategy':s,'trades':len(vals),'wins':wins,'losses':losses,'net_pnl':round(net,2),'win_rate_pct':round(wins/len(vals)*100,2) if vals else 0,'profit_factor':pf,'small_capital_suitability':suitability,'rank_score':round(net + wins*50 - losses*40,2)})
        if not rows:
            for c in candidates or []:
                s=str(c.get('selected_strategy') or c.get('candidate_strategy') or c.get('profile.name') or 'UNKNOWN')
                rows.append({'strategy':s,'trades':0,'net_pnl':0,'win_rate_pct':0,'profit_factor':0,'small_capital_suitability':'CANDIDATE_ONLY','rank_score':_f(c.get('final_trade_score') or c.get('score'))})
        rows=sorted(rows,key=lambda x:x.get('rank_score',0),reverse=True)
        return {'best_strategy_today': rows[0]['strategy'] if rows else 'WAIT', 'avoid_strategy_today': rows[-1]['strategy'] if len(rows)>1 else 'NONE', 'ranking': rows[:30], 'best_time_window':'Use performance page after enough trades', 'worst_time_window':'Use performance page after enough trades', 'best_instrument':'NIFTY/BANKNIFTY based on live P&L and quality score'}
