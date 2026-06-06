from __future__ import annotations
from typing import Any, Dict, List

class IVSmileModel:
    """Extracts smile statistics per expiry and option side."""
    def build(self, surface: Dict[str, Any]) -> Dict[str, Any]:
        smiles={}
        for expiry, pts in surface.get('by_expiry',{}).items():
            item={}
            for opt in ('CE','PE'):
                side=sorted([p for p in pts if p.get('option_type')==opt], key=lambda x:x['strike'])
                if not side: continue
                ivs=[float(p.get('iv_smoothed',p['iv'])) for p in side]
                item[opt]={'min_iv':round(min(ivs),6),'max_iv':round(max(ivs),6),'avg_iv':round(sum(ivs)/len(ivs),6),'curvature':round((max(ivs)-min(ivs))/max(0.001,sum(ivs)/len(ivs)),6),'points':side}
            smiles[expiry]=item
        return smiles
