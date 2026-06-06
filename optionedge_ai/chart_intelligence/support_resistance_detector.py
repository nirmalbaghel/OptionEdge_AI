from __future__ import annotations
from typing import Any, Dict, List

class SupportResistanceDetector:
    def detect(self, candles: List[Dict[str, Any]], lookback: int = 40) -> Dict[str, Any]:
        if not candles: return {'supports': [], 'resistances': [], 'nearest_support': None, 'nearest_resistance': None, 'confidence': 0.0}
        recent=candles[-lookback:]
        close=float(recent[-1]['close'])
        levels=[]
        for i,c in enumerate(recent):
            levels.append(float(c['high'])); levels.append(float(c['low']))
        rng=max(max(levels)-min(levels),1e-9); tol=rng*0.012
        clusters=[]
        for lvl in sorted(levels):
            placed=False
            for cl in clusters:
                if abs(cl['level']-lvl)<=tol:
                    cl['level']=(cl['level']*cl['touches']+lvl)/(cl['touches']+1); cl['touches']+=1; placed=True; break
            if not placed: clusters.append({'level':lvl,'touches':1})
        clusters=[c for c in clusters if c['touches']>=2]
        supports=sorted([c for c in clusters if c['level']<close], key=lambda x: abs(x['level']-close))
        resistances=sorted([c for c in clusters if c['level']>close], key=lambda x: abs(x['level']-close))
        conf=min(100.0, sum(c['touches'] for c in clusters)*4)
        return {'supports': supports[:5], 'resistances': resistances[:5], 'nearest_support': supports[0]['level'] if supports else None, 'nearest_resistance': resistances[0]['level'] if resistances else None, 'confidence': conf}
