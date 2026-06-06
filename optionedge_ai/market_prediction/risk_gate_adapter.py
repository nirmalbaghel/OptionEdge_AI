from __future__ import annotations

from typing import Any, Dict


class PredictionRiskGateAdapter:
    """Converts prediction report into advisory risk-gate effects."""

    def to_gate_record(self, report: Dict[str, Any]) -> Dict[str, Any]:
        impact = report.get("trade_permission_impact", "WAIT_FOR_CONFIRMATION")
        return {
            "approved": impact == "ALLOW",
            "impact": impact,
            "severity": "HIGH" if impact == "BLOCK_NO_TRADE" else "MEDIUM" if impact != "ALLOW" else "LOW",
            "entry_quality_grade": report.get("entry_quality_grade"),
            "fakeout_risk": report.get("fakeout_risk"),
            "premium_decay_risk": report.get("premium_decay_risk"),
            "no_trade_risk": report.get("no_trade_risk"),
            "reason": report.get("simple_action"),
        }
