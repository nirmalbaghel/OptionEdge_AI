from __future__ import annotations

from typing import Iterable, Optional

from .models import IntelligenceCheck, TradeIntelligenceDecision


class DecisionExplanationBuilder:
    def build(self, instrument: str, strategy_name: Optional[str], checks: Iterable[IntelligenceCheck], quality_score: float, approved: bool, action: str) -> dict:
        checks = list(checks or [])
        hard = []
        warn = []
        for c in checks:
            if not c.approved:
                hard.extend(c.reasons)
            warn.extend(c.warnings)
        return {
            "instrument": instrument,
            "strategy": strategy_name,
            "decision": "APPROVED" if approved else action,
            "trade_quality_score": round(float(quality_score or 0), 2),
            "primary_block": hard[0] if hard else "None",
            "hard_reject_reasons": hard[:12],
            "warnings": warn[:12],
            "mtf_model": "30m/15m direction → 5m setup → 3m/1m entry timing",
            "risk_model": "OI/options data safety → capital/risk approval → final gate",
            "checks": [{"name": c.name, "approved": c.approved, "action": c.action, "score": c.score, "severity": c.severity, "reasons": c.reasons[:4], "warnings": c.warnings[:4], "metrics": c.metrics} for c in checks],
        }
