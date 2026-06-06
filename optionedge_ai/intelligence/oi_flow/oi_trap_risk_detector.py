from __future__ import annotations

from typing import Any


class OITrapRiskDetector:
    def detect(self, *, buildup_state: str, flow_state: str, call_writing_strength: float, put_writing_strength: float, conflict: str) -> dict[str, Any]:
        score = 0.0
        reasons: list[str] = []
        if buildup_state in {"SHORT_COVERING", "LONG_UNWINDING"}:
            score += 34; reasons.append("covering_or_unwinding_only_move")
        if conflict == "CONFLICT" or flow_state == "CONFLICT_OR_NEUTRAL":
            score += 22; reasons.append("oi_conflict_or_neutral_flow")
        if call_writing_strength >= 70 or put_writing_strength >= 70:
            score += 18; reasons.append("aggressive_writer_pressure")
        risk = "HIGH" if score >= 55 else "MEDIUM" if score >= 30 else "LOW"
        return {"trap_risk": risk, "trap_risk_score": round(score, 2), "trap_reasons": reasons}
