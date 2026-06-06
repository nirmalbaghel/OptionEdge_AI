from __future__ import annotations

from typing import Any, List

from .models import IntelligenceCheck
from .utils import clamp, safe_float


class RiskApprovalEngine:
    """Final capital/risk safety gate before execution."""

    def evaluate(self, rr: Any, portfolio_snapshot: Any, risk_ok: bool, risk_reasons: List[str] | None = None) -> IntelligenceCheck:
        risk_reasons = risk_reasons or []
        hard = False
        warnings = []
        reasons = []
        score = 78.0
        if not risk_ok:
            hard = True; score = min(score, 35); reasons.extend(risk_reasons or ["Pre-trade risk checker rejected trade"])
        if rr is not None:
            if not getattr(rr, "approved", False):
                hard = True; score = min(score, 35); reasons.append(getattr(rr, "reason", "Risk/reward rejected"))
            rr_ratio = safe_float(getattr(rr, "rr_ratio", 0), 0)
            pop = safe_float(getattr(rr, "probability_of_profit", 0), 0)
            ev = safe_float(getattr(rr, "net_expected_value", getattr(rr, "expected_value", 0)), 0)
            if rr_ratio < 1.2:
                hard = True; reasons.append(f"RR too low: {rr_ratio}")
            elif rr_ratio < 1.5:
                warnings.append("RR is acceptable but not strong")
            score += min(14, rr_ratio * 4) + (pop - 0.45) * 20 + (5 if ev > 0 else -5)
        if portfolio_snapshot is not None:
            if not getattr(portfolio_snapshot, "approved", True):
                hard = True; reasons.extend(getattr(portfolio_snapshot, "reasons", []) or ["Portfolio risk rejected trade"])
            if abs(safe_float(getattr(portfolio_snapshot, "net_delta", 0), 0)) > 450:
                warnings.append("Portfolio delta is elevated after proposed trade")
            if abs(safe_float(getattr(portfolio_snapshot, "net_gamma", 0), 0)) > 4.5:
                warnings.append("Portfolio gamma is elevated after proposed trade")
        score = clamp(score)
        if hard: score = min(score, 38)
        return IntelligenceCheck(
            name="risk_approval_engine",
            approved=not hard,
            action="REJECT" if hard else ("REDUCE_SIZE" if warnings and score < 78 else "ALLOW"),
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or ["Capital, RR and portfolio risk accepted"],
            warnings=warnings,
            metrics={"rr_ratio": safe_float(getattr(rr, "rr_ratio", 0), 0) if rr else 0, "probability_of_profit": safe_float(getattr(rr, "probability_of_profit", 0), 0) if rr else 0, "net_delta": safe_float(getattr(portfolio_snapshot, "net_delta", 0), 0) if portfolio_snapshot else 0, "net_gamma": safe_float(getattr(portfolio_snapshot, "net_gamma", 0), 0) if portfolio_snapshot else 0},
        )
