from __future__ import annotations
from typing import Any, Dict, Iterable
from optionedge_ai.common.numerics import clamp, safe_float

class ConfidenceScoringEngine:
    def score(self, components: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        rows=list(components or [])
        if not rows: return {"confidence":0,"quality":"NO_DATA","explainability":[]}
        weighted=sum(safe_float(r.get("confidence"))*safe_float(r.get("weight"),1) for r in rows)
        wsum=sum(safe_float(r.get("weight"),1) for r in rows) or 1
        confidence=clamp(weighted/wsum)
        coverage=clamp(len([r for r in rows if safe_float(r.get("confidence"))>0])/max(len(rows),1)*100)
        final=round(confidence*0.75+coverage*0.25,2)
        return {"confidence":final,"coverage":coverage,"quality":"HIGH" if final>=75 else "MEDIUM" if final>=55 else "LOW","explainability":[str(r.get("name") or r.get("category")) for r in rows]}
