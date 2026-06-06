from __future__ import annotations
from collections import defaultdict
from typing import Any, Dict, Iterable, List
from optionedge_ai.common.numerics import safe_float

class SignalConflictResolver:
    def resolve(self, signals: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
        buckets=defaultdict(float); details=[]
        for s in signals or []:
            direction=str(s.get("direction") or s.get("final_direction") or "NEUTRAL").upper()
            val=abs(safe_float(s.get("score") or s.get("confidence")))*safe_float(s.get("weight"),1)
            buckets[direction]+=val
            details.append({"name":s.get("name") or s.get("signal_type"),"direction":direction,"weight":val})
        bull=buckets.get("BULLISH",0); bear=buckets.get("BEARISH",0)
        conflict=(min(bull,bear)/max(max(bull,bear),1))*100 if bull and bear else 0.0
        return {"conflict_score":round(conflict,2),"dominant_direction":"BULLISH" if bull>bear else "BEARISH" if bear>bull else "NEUTRAL","hard_conflict":conflict>=65,"details":details}
