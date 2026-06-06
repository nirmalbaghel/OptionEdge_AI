from __future__ import annotations
from typing import Any, Dict, Iterable, List
from optionedge_ai.common.numerics import max_drawdown, safe_float

class PerformanceAnalyzer:
    def analyze(self, trades: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        rows=list(trades or []); pnl=[safe_float(t.get("net_pnl") or t.get("pnl")) for t in rows]
        wins=[p for p in pnl if p>0]; losses=[p for p in pnl if p<0]; equity=[]; total=0.0
        for p in pnl: total+=p; equity.append(total)
        pf=round(sum(wins)/abs(sum(losses)),3) if losses else (999.0 if wins else 0.0)
        expectancy=(sum(pnl)/len(pnl)) if pnl else 0.0
        return {"trades":len(pnl),"net_pnl":round(sum(pnl),2),"win_rate_pct":round(len(wins)/len(pnl)*100,2) if pnl else 0.0,"profit_factor":pf,"expectancy":round(expectancy,2),"avg_win":round(sum(wins)/len(wins),2) if wins else 0.0,"avg_loss":round(sum(losses)/len(losses),2) if losses else 0.0,"max_drawdown":round(max_drawdown(equity),2),"equity_curve":equity}
