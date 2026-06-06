from __future__ import annotations

from typing import Any, Dict, List

from .models import AIDriftReport, AIFeatureVector, clamp


def _f(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


class ModelDriftMonitor:
    def evaluate(self, feature: AIFeatureVector, recent_rows: List[Dict[str, Any]], threshold: float = 0.35) -> AIDriftReport:
        if len(recent_rows) < 30:
            return AIDriftReport(feature.timestamp, feature.instrument, "WARMING_UP", 0.0, "Not enough AI feature history for drift scoring yet.")
        fields = ["chart_score", "liquidity_score", "spread_score", "iv_rank", "expected_move_pct", "candidate_score"]
        drifts: Dict[str, float] = {}
        for field in fields:
            vals = [_f(r.get(field)) for r in recent_rows if str(r.get(field, "")) not in {"", "None", "null"}]
            if not vals:
                continue
            avg = sum(vals) / len(vals)
            current = _f(getattr(feature, field))
            scale = max(abs(avg), 1.0)
            drifts[field] = min(1.0, abs(current - avg) / scale)
        score = sum(drifts.values()) / len(drifts) if drifts else 0.0
        status = "DRIFT" if score >= threshold else "STABLE"
        reason = "Current market features differ materially from recent AI feature history." if status == "DRIFT" else "Current AI feature distribution is close to recent history."
        return AIDriftReport(feature.timestamp, feature.instrument, status, round(score, 4), reason, {k: round(v, 4) for k, v in drifts.items()})
