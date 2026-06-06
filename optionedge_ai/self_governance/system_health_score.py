
from __future__ import annotations
from typing import Any, Dict

def _f(v: Any, default: float=0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default

class SystemHealthScore:
    """Aggregates existing gate quality into a single 0-100 operating score.

    This never invents market data. It only reads dynamic outputs already produced
    by data-truth, execution-quality, broker-truth, portfolio, edge-proof and
    capital/small-capital layers.
    """
    def calculate(self, metrics: Dict[str, Any]) -> float:
        score = 100.0
        score -= max(0.0, 85.0 - _f(metrics.get("data_truth_score"), 85.0)) * 0.55
        score -= max(0.0, 70.0 - _f(metrics.get("execution_quality_score"), 70.0)) * 0.45
        score -= max(0.0, 70.0 - _f(metrics.get("edge_confidence"), 70.0)) * 0.35
        score -= max(0.0, _f(metrics.get("portfolio_heat_pct"), 0.0) - _f(metrics.get("max_portfolio_heat_pct"), 12.0)) * 3.0
        score -= max(0.0, _f(metrics.get("slippage_risk_pct"), 0.0) - _f(metrics.get("max_slippage_risk_pct"), 0.9)) * 10.0
        score -= _f(metrics.get("loss_cluster_count"), 0.0) * 6.0
        if str(metrics.get("broker_truth_status", "SAFE")).upper() not in {"SAFE", "OK", "SKIPPED", ""}:
            score -= 35.0
        if str(metrics.get("data_truth_status", "SAFE")).upper() in {"BLOCKED", "ERROR", "UNSAFE"}:
            score -= 45.0
        return round(max(0.0, min(100.0, score)), 2)
