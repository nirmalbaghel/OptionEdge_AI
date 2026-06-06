from __future__ import annotations
from typing import Any, Dict, List

class LiquidityRanker:
    """Ranks strikes by executable quality, spread, volume and OI."""
    def rank(self, rows: List[Dict[str, Any]], atm: float | None=None) -> Dict[str, Any]:
        ranked=[]
        max_vol=max([float(r.get('ce_volume') or 0)+float(r.get('pe_volume') or 0) for r in rows] or [1])
        max_oi=max([float(r.get('ce_oi') or 0)+float(r.get('pe_oi') or 0) for r in rows] or [1])
        for r in rows:
            k=float(r.get('strike') or 0)
            q=float(r.get('quality') or 0)
            vol=float(r.get('ce_volume') or 0)+float(r.get('pe_volume') or 0)
            oi=float(r.get('ce_oi') or 0)+float(r.get('pe_oi') or 0)
            spread=float(r.get('avg_spread_pct') or 999)
            dist=abs(k-atm)/max(1,atm) if atm else 0
            score=0.35*q+0.25*min(100,vol/max_vol*100)+0.25*min(100,oi/max_oi*100)+0.15*max(0,100-spread*25)-dist*50
            ranked.append({'strike':k,'liquidity_rank_score':round(max(0,min(100,score)),2),'volume':vol,'oi':oi,'avg_spread_pct':spread})
        ranked.sort(key=lambda x:x['liquidity_rank_score'], reverse=True)
        return {'quality':round(sum(x['liquidity_rank_score'] for x in ranked[:5])/max(1,min(5,len(ranked))),2) if ranked else 0.0,'ranked':ranked}
