from __future__ import annotations
from statistics import median
from typing import Any, Dict, List

class IVQualityFilter:
    """Rejects unstable/bad IVs and smooths far OTM tails."""
    def filter_points(self, points: List[Dict[str, Any]], min_iv=0.03, max_iv=2.5) -> Dict[str, Any]:
        valid=[]; rejected=[]
        ivs=[float(p['iv']) for p in points if p.get('iv') is not None and min_iv<=float(p['iv'])<=max_iv]
        med=median(ivs) if ivs else None
        for p in points:
            iv=p.get('iv')
            if iv is None or not (min_iv<=float(iv)<=max_iv):
                q=dict(p); q['reject_reason']='iv_out_of_bounds'; rejected.append(q); continue
            if med is not None and abs(float(iv)-med)>max(0.25, med*1.25):
                q=dict(p); q['reject_reason']='iv_outlier'; rejected.append(q); continue
            valid.append(dict(p))
        return {'valid':valid,'rejected':rejected,'median_iv':med,'quality_score':round(len(valid)/max(1,len(points))*100,2)}
    def smooth_by_strike(self, points: List[Dict[str, Any]], window: int=2) -> List[Dict[str, Any]]:
        pts=sorted([dict(p) for p in points if p.get('iv') is not None], key=lambda x:(x.get('expiry',''), float(x.get('strike') or 0), x.get('option_type','')))
        out=[]
        for i,p in enumerate(pts):
            lo=max(0,i-window); hi=min(len(pts),i+window+1)
            vals=[float(x['iv']) for x in pts[lo:hi] if x.get('expiry')==p.get('expiry') and x.get('option_type')==p.get('option_type')]
            q=dict(p); q['iv_smoothed']=round(sum(vals)/len(vals),6) if vals else p.get('iv')
            out.append(q)
        return out
