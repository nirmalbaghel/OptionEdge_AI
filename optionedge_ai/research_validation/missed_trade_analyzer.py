from __future__ import annotations
from typing import Any, Dict, List

class MissedTradeAnalyzer:
    """Summarizes rejected setups that later showed favorable evidence when such logs exist."""
    def analyze(self, rows: List[Dict[str,Any]]) -> Dict[str,Any]:
        missed=[r for r in rows if str(r.get('missed_opportunity') or r.get('would_have_won') or '').lower() in {'1','true','yes'}]
        sample=len(rows); rate=round(len(missed)/sample,4) if sample else 0.0
        return {'sample':sample,'missed_good_setup_rate':rate,'status':'REVIEW_THRESHOLDS' if rate>0.35 and sample>=20 else 'NORMAL','plain_english':'Missed opportunity analysis shows whether the system is rejecting too many good setups.'}
