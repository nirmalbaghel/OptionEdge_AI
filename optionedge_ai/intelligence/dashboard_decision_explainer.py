from __future__ import annotations

from typing import Any, Dict, List


class DashboardDecisionExplainer:
    """Plain-English dashboard summary for Why Trade / Why No Trade."""

    def build(self, *, instrument: str, strategy_name: str | None, approved: bool, action: str,
              checks: List[Any], quality_score: float) -> Dict[str, Any]:
        by_name = {getattr(c, "name", ""): c for c in checks or []}
        threshold = by_name.get("adaptive_threshold_engine")
        capital = by_name.get("capital_aware_strategy_selector")
        premium = by_name.get("premium_quality_engine") or by_name.get("option_premium_risk_engine")
        trend = by_name.get("trend_day_classifier")
        lunch = by_name.get("lunch_chop_context_analyzer")
        follow = by_name.get("trade_followup_engine")
        blockers: List[str] = []
        warnings: List[str] = []
        for c in checks or []:
            if not getattr(c, "approved", True):
                blockers.extend(list(getattr(c, "reasons", []) or []))
            warnings.extend(list(getattr(c, "warnings", []) or []))
        status = "TRADE APPROVED" if approved else ("WAIT / WATCH" if action in {"WATCH", "WAIT", "CANDIDATE_REVIEW"} else "NO TRADE")
        primary = "Setup passed institutional gates." if approved else (blockers[0] if blockers else "Setup is not clean enough for execution.")
        next_action = "Execute with configured risk controls." if approved else "Wait for confirmation or let the system re-check next candles."
        if follow and getattr(follow, "action", "") not in {"NO_FOLLOWUP", ""}:
            next_action = "Keep setup on watch and re-check next 1-3 candles."
        return {
            "instrument": instrument,
            "strategy": strategy_name,
            "trade_status": status,
            "primary_reason": primary,
            "next_action": next_action,
            "quality_score": round(float(quality_score or 0), 2),
            "required_score": (getattr(threshold, "metrics", {}) or {}).get("required_score") if threshold else None,
            "trend_day": (getattr(trend, "metrics", {}) or {}).get("trend_day_type") if trend else None,
            "lunch_context": (getattr(lunch, "metrics", {}) or {}).get("lunch_context") if lunch else None,
            "capital_mode": (getattr(capital, "metrics", {}) or {}).get("position_rule") if capital else None,
            "premium_quality_score": getattr(premium, "score", None) if premium else None,
            "blockers": blockers[:8],
            "warnings": warnings[:8],
        }
