from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

SCHEMA_VERSION = "market-prediction-v1.0.0"


@dataclass
class PredictionSignal:
    name: str
    direction: str = "NEUTRAL"
    score: float = 50.0
    confidence: float = 0.0
    impact: str = "INFO"
    plain_english: str = ""
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class MarketPredictionInput:
    instrument: str
    timestamp: datetime
    mtf_candles: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    market: Any = None
    chain: Any = None
    volatility: Any = None
    chart: Any = None
    professional_context: Any = None
    open_position: Optional[Dict[str, Any]] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class MarketPredictionReport:
    schema_version: str
    prediction_id: str
    timestamp: str
    instrument: str
    primary_timeframe: str
    next_candle_bias: str
    next_candle_confidence: float
    next_candle_type: str
    expected_range_low: Optional[float]
    expected_range_high: Optional[float]
    market_move_bias: str
    market_move_confidence: float
    market_regime: str
    trend_strength: str
    breakout_probability: float
    fakeout_risk: str
    reversal_risk: str
    continuation_probability: float
    range_bound_probability: float
    volatility_expansion_probability: float
    premium_decay_risk: str
    premium_momentum_side: str
    entry_quality_grade: str
    entry_quality_score: float
    exit_risk: str
    stoploss_safety: str
    trade_failure_risk: str
    no_trade_risk: str
    trade_permission_impact: str
    invalidation_level: Optional[float]
    confirmation_level: Optional[float]
    expected_behavior: str
    plain_summary: str
    simple_action: str
    key_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    signals: List[PredictionSignal] = field(default_factory=list)
    mtf_alignment: Dict[str, Any] = field(default_factory=dict)
    module_scores: Dict[str, Any] = field(default_factory=dict)
    dashboard_cards: List[Dict[str, Any]] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        return data


@dataclass
class PredictionOutcomeRecord:
    prediction_id: str
    timestamp: str
    instrument: str
    predicted_bias: str
    actual_bias: str
    direction_correct: bool
    predicted_low: Optional[float]
    predicted_high: Optional[float]
    actual_low: Optional[float]
    actual_high: Optional[float]
    range_touched: bool
    confidence: float
    failure_reason: str = ""
    learning_tag: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
