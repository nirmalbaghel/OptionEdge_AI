from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


def clamp(value: float, low: float = 0.0, high: float = 1.0) -> float:
    try:
        return max(low, min(high, float(value)))
    except Exception:
        return low


@dataclass
class AIFeatureVector:
    timestamp: str
    instrument: str
    mode: str
    strategy: str = ""
    setup_key: str = ""
    regime: str = "UNKNOWN"
    chart_direction: str = "UNKNOWN"
    chart_score: float = 0.0
    regime_confidence: float = 0.0
    trend_strength: float = 0.0
    liquidity_score: float = 0.0
    spread_score: float = 0.0
    oi_score: float = 0.0
    iv_rank: float = 0.0
    iv_percentile: float = 0.0
    expected_move_pct: float = 0.0
    realized_vol: float = 0.0
    implied_vol: float = 0.0
    premium_decay_risk_score: float = 0.0
    data_truth_score: float = 100.0
    volatility_score: float = 50.0
    trade_quality_score: float = 0.0
    rr_ratio: float = 0.0
    probability_of_profit: float = 0.0
    expected_value: float = 0.0
    tail_risk_score: float = 0.0
    smart_execution_score: float = 0.0
    expected_slippage_pct: float = 0.0
    mtf_alignment_score: float = 0.0
    orderflow_score: float = 0.0
    market_prediction_score: float = 0.0
    candidate_score: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AIPredictionReport:
    timestamp: str
    instrument: str
    strategy: str
    mode: str
    authority: str = "SHADOW_ONLY"
    status: str = "OBSERVE"
    regime_probability: float = 0.0
    breakout_probability: float = 0.0
    range_probability: float = 0.0
    premium_decay_risk: float = 0.0
    slippage_risk: float = 0.0
    false_breakout_probability: float = 0.0
    entry_quality: float = 0.0
    exit_urgency: float = 0.0
    confidence: float = 0.0
    drift_status: str = "UNKNOWN"
    model_version: str = "AI_SHADOW_V1"
    recommended_action: str = "OBSERVE_ONLY"
    reason: str = "AI shadow model is advisory only and cannot place trades."
    blockers: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    feature_snapshot: Dict[str, Any] = field(default_factory=dict)
    dashboard_summary: Dict[str, Any] = field(default_factory=dict)

    @property
    def approved_for_execution(self) -> bool:
        # Sandbox-first rule: AI never approves execution by itself.
        return False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AIDriftReport:
    timestamp: str
    instrument: str
    status: str
    drift_score: float
    reason: str
    feature_drift: Dict[str, float] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
