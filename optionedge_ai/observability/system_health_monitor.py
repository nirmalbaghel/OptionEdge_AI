from __future__ import annotations
from typing import Dict, Any
class SystemHealthMonitor:
    def score(self, latency: Dict[str,Any]|None=None, data_quality: Dict[str,Any]|None=None, errors: Dict[str,Any]|None=None) -> Dict[str,Any]:
        score=100.0
        if latency and latency.get('max_latency_ms',0)>3000: score-=15
        if data_quality: score-=max(0,100-data_quality.get('quality_score',100))*0.5
        if errors: score-=min(40, errors.get('count',0)*5)
        score=max(0,round(score,2))
        return {"health_score":score,"status":"OK" if score>=80 else "DEGRADED" if score>=55 else "CRITICAL"}
