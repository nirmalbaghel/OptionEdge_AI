from __future__ import annotations
from typing import Any, Dict, Iterable
class DataQualityMonitor:
    def evaluate_candles(self, candles: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        rows=list(candles or []); missing=sum(1 for r in rows if not r.get('close')); stale=False
        return {"rows":len(rows),"missing_close":missing,"quality_score":max(0,100-missing*5),"stale":stale,"passed":len(rows)>0 and missing==0}
