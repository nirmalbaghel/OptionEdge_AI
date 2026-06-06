from __future__ import annotations
from typing import Any, Dict

def _f(v: Any, default: float=0.0)->float:
    try: return float(v)
    except Exception: return default

class PremiumAffordabilityEngine:
    def evaluate(self, *, available_capital: float, required_capital: float, max_risk_allowed: float, premium_outflow: float = 0.0) -> Dict[str, Any]:
        available = _f(available_capital); required = _f(required_capital); max_risk = _f(max_risk_allowed); premium = _f(premium_outflow)
        if available <= 0:
            return {"approved": False, "status": "NO_CAPITAL", "reason": "Available capital is zero/unavailable."}
        cap_pct = required / available * 100.0 if available else 999.0
        risk_ok = required <= max(max_risk, 1.0) if max_risk else required <= available * 0.02
        affordability = "GOOD" if cap_pct <= 1.0 else "ACCEPTABLE" if cap_pct <= 2.5 else "TIGHT" if cap_pct <= 5.0 else "EXPENSIVE"
        approved = required <= available and risk_ok and affordability != "EXPENSIVE"
        return {"approved": approved, "status": affordability if approved else "BLOCKED", "capital_use_pct": round(cap_pct,2), "risk_ok": risk_ok, "premium_outflow": premium, "reason": "Affordable within small-capital risk budget." if approved else "Required capital/premium exceeds small-capital risk budget."}
