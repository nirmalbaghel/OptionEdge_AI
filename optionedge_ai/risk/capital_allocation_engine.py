from __future__ import annotations
from typing import Dict, Any
from optionedge_ai.common.numerics import clamp, safe_float

class CapitalAllocationEngine:
    def allocate(self, capital: float, strategy_score: float, risk_health_score: float, base_allocation_pct: float = 10.0, max_allocation_pct: float = 25.0) -> Dict[str, Any]:
        quality=clamp(safe_float(strategy_score))*0.6+clamp(safe_float(risk_health_score))*0.4
        pct=min(max_allocation_pct, base_allocation_pct*(quality/70.0)) if quality>0 else 0.0
        amount=safe_float(capital)*pct/100.0
        return {"allocation_pct":round(pct,3),"allocation_amount":round(amount,2),"quality_score":round(quality,2),"reason":"OK" if pct>0 else "NO_ALLOCATION"}
