from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.common.numerics import safe_float

class TradeRejectionEngine:
    def evaluate(self, context: Dict[str, Any]) -> Dict[str, Any]:
        reasons: List[str]=[]
        if safe_float(context.get("rr_ratio")) < safe_float(context.get("min_rr",1.2)): reasons.append("LOW_RR")
        if safe_float(context.get("probability_of_profit")) < safe_float(context.get("min_pop",0.45)): reasons.append("LOW_POP")
        if safe_float(context.get("net_expected_value")) < 0: reasons.append("NEGATIVE_EV")
        if context.get("regime_strategy_mismatch"): reasons.append("REGIME_STRATEGY_MISMATCH")
        if context.get("chart_conflict"): reasons.append("CHART_STRATEGY_CONFLICT")
        if context.get("symbol_resolution_failed"): reasons.append("SYMBOL_RESOLUTION_FAILED")
        if context.get("margin_unknown") or safe_float(context.get("margin_available"),1) <= 0: reasons.append("INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN")
        return {"rejected": bool(reasons), "primary_reject_reason": reasons[0] if reasons else None, "secondary_reject_reasons": reasons[1:], "severity": "BLOCKER" if reasons else "NONE"}
