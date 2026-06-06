from __future__ import annotations
from typing import Any, Dict, List

class FalsePositiveAnalyzer:
    """Detects setups that were approved/executed but produced loss after costs."""
    def analyze(self, rows: List[Dict[str,Any]]) -> Dict[str,Any]:
        vals=[float(r['r_multiple']) for r in rows if r.get('r_multiple') is not None]
        if not vals: return {'sample':0,'false_positive_rate':0.0,'status':'NO_DATA'}
        losers=sum(1 for v in vals if v<0)
        rate=round(losers/len(vals),4)
        return {'sample':len(vals),'false_positive_rate':rate,'status':'HIGH_FALSE_POSITIVE_RISK' if rate>0.58 else 'NORMAL','plain_english':'High false-positive risk means the setup often looked good but still lost money.'}
