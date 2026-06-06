from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List


def _f(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


class RegimeModelTrainer:
    """Lightweight, deterministic online calibration from stored shadow features.

    The project intentionally avoids an uncontrolled black-box model in live flow.
    This trainer summarizes evidence so the shadow engine can report confidence
    and drift, while still staying advisory-only.
    """

    def train_summary(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not rows:
            return {"sample_size": 0, "status": "NO_EVIDENCE", "regime_baselines": {}}
        grouped = defaultdict(list)
        for r in rows:
            grouped[str(r.get("regime") or "UNKNOWN")].append(r)
        baselines: Dict[str, Dict[str, float]] = {}
        for regime, vals in grouped.items():
            n = len(vals)
            baselines[regime] = {
                "sample_size": n,
                "avg_chart_score": sum(_f(v.get("chart_score")) for v in vals) / n,
                "avg_liquidity_score": sum(_f(v.get("liquidity_score")) for v in vals) / n,
                "avg_spread_score": sum(_f(v.get("spread_score")) for v in vals) / n,
                "avg_iv_rank": sum(_f(v.get("iv_rank")) for v in vals) / n,
                "avg_expected_move_pct": sum(_f(v.get("expected_move_pct")) for v in vals) / n,
                "avg_candidate_score": sum(_f(v.get("candidate_score")) for v in vals) / n,
            }
        return {"sample_size": len(rows), "status": "CALIBRATED" if len(rows) >= 50 else "WARMING_UP", "regime_baselines": baselines}
