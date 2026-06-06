from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List


def _f(v: Any, default: float=0.0)->float:
    try:
        if v in (None,'','None','null'): return default
        return float(v)
    except Exception: return default

@dataclass(frozen=True)
class PerformanceAnalyticsReport:
    summary: Dict[str, Any]
    by_strategy: List[Dict[str, Any]]
    by_time_bucket: List[Dict[str, Any]]
    rejection_reasons: List[Dict[str, Any]]
    small_capital: Dict[str, Any]
    missed_opportunities: List[Dict[str, Any]]
    def to_dict(self)->Dict[str,Any]: return dict(self.__dict__)

class TradePerformanceAnalytics:
    """Performance dashboard metrics: win rate, PF, average win/loss,
    max drawdown, best/worst strategy, best time of day, rejection reasons,
    missed opportunity review, and small-capital performance.
    """
    def build(self, trades: Iterable[Dict[str,Any]], decisions: Iterable[Dict[str,Any]] | None = None, candidates: Iterable[Dict[str,Any]] | None = None)->PerformanceAnalyticsReport:
        trades=list(trades or []); decisions=list(decisions or []); candidates=list(candidates or [])
        pnl=[_f(t.get('net_pnl') or t.get('net_pnl_proxy') or t.get('pnl')) for t in trades]
        wins=[x for x in pnl if x>0]; losses=[x for x in pnl if x<0]
        eq=[]; cur=0.0; peak=0.0; maxdd=0.0
        for x in pnl:
            cur+=x; peak=max(peak,cur); maxdd=min(maxdd, cur-peak); eq.append(cur)
        summary={'trades':len(trades),'wins':len(wins),'losses':len(losses),'win_rate_pct':round(len(wins)/len(trades)*100,2) if trades else 0.0,'net_pnl':round(sum(pnl),2),'avg_profit':round(sum(wins)/len(wins),2) if wins else 0.0,'avg_loss':round(sum(losses)/len(losses),2) if losses else 0.0,'profit_factor':round(sum(wins)/abs(sum(losses)),2) if losses else (999.0 if wins else 0.0),'max_drawdown':round(maxdd,2)}
        by_strategy=self._group(trades,'strategy') or self._group(trades,'selected_strategy')
        by_time=self._time_buckets(trades)
        reject_counter=Counter()
        for r in list(decisions)+list(candidates):
            reason=r.get('primary_reject_reason') or r.get('no_execution_reason') or r.get('human_explanation') or r.get('reason')
            if reason: reject_counter[str(reason)] += 1
        rejections=[{'reason':k,'count':v} for k,v in reject_counter.most_common(15)]
        small=[t for t in trades if 'SMALL' in str(t.get('capital_mode') or t.get('risk_policy') or '').upper()]
        sp=[_f(t.get('net_pnl') or t.get('net_pnl_proxy') or t.get('pnl')) for t in small]
        small_cap={'trades':len(small),'net_pnl':round(sum(sp),2),'win_rate_pct':round(len([x for x in sp if x>0])/len(sp)*100,2) if sp else 0.0,'policy':'DEFINED_RISK_LOW_QUANTITY_ONLY'}
        missed=[]
        for r in decisions[-200:]:
            text=' '.join(str(r.get(k,'')) for k in ('human_explanation','primary_reject_reason','reasons','intelligence_summary'))
            if 'missed' in text.lower() or 'over-conservative' in text.lower() or 'follow' in text.lower():
                missed.append({'timestamp':r.get('timestamp'),'instrument':r.get('instrument'),'strategy':r.get('selected_strategy'),'reason':r.get('human_explanation') or r.get('primary_reject_reason')})
        return PerformanceAnalyticsReport(summary,by_strategy,by_time,rejections,small_cap,missed[-50:])
    def _group(self,trades:List[Dict[str,Any]],key:str)->List[Dict[str,Any]]:
        g=defaultdict(list)
        for t in trades:
            name=t.get(key)
            if name: g[str(name)].append(t)
        out=[]
        for name,rows in g.items():
            p=[_f(r.get('net_pnl') or r.get('net_pnl_proxy') or r.get('pnl')) for r in rows]
            wins=[x for x in p if x>0]; losses=[x for x in p if x<0]
            out.append({'strategy':name,'trades':len(rows),'net_pnl':round(sum(p),2),'win_rate_pct':round(len(wins)/len(rows)*100,2) if rows else 0,'profit_factor':round(sum(wins)/abs(sum(losses)),2) if losses else (999.0 if wins else 0.0)})
        return sorted(out,key=lambda x:x['net_pnl'], reverse=True)
    def _time_buckets(self,trades:List[Dict[str,Any]])->List[Dict[str,Any]]:
        g=defaultdict(list)
        for t in trades:
            ts=str(t.get('entry_time') or t.get('timestamp') or '')
            bucket=ts[11:13]+':00' if len(ts)>=13 else 'UNKNOWN'
            g[bucket].append(t)
        return [{'time_bucket':k,'trades':len(v),'net_pnl':round(sum(_f(r.get('net_pnl') or r.get('net_pnl_proxy') or r.get('pnl')) for r in v),2)} for k,v in sorted(g.items())]
