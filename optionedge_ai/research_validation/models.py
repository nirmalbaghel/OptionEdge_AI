from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List

@dataclass(frozen=True)
class EdgeMetrics:
    sample_size: int = 0
    expectancy_r: float = 0.0
    win_rate: float = 0.0
    avg_win_r: float = 0.0
    avg_loss_r: float = 0.0
    profit_factor: float = 0.0
    max_drawdown_r: float = 0.0
    slippage_adjusted_expectancy_r: float = 0.0
    total_r: float = 0.0
    def to_dict(self) -> Dict[str, Any]: return asdict(self)

@dataclass(frozen=True)
class WalkForwardResult:
    fold_count: int
    pass_count: int
    pass_rate: float
    train_expectancy_r: float
    test_expectancy_r: float
    fold_expectancies: List[float] = field(default_factory=list)
    status: str = 'UNKNOWN'
    def to_dict(self) -> Dict[str, Any]: return asdict(self)

@dataclass(frozen=True)
class BootstrapResult:
    trials: int
    ci_low: float
    ci_high: float
    positive_edge_probability: float
    p_value: float
    status: str
    def to_dict(self) -> Dict[str, Any]: return asdict(self)

@dataclass(frozen=True)
class ValidationDecision:
    timestamp: str
    instrument: str
    strategy: str
    setup_key: str
    regime: str
    approval_status: str
    action: str
    approved_for_live: bool
    approved_for_paper: bool
    confidence_score: float
    reason_code: str
    plain_english_summary: str
    next_action: str
    metrics: Dict[str, Any] = field(default_factory=dict)
    blockers: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    def to_dict(self) -> Dict[str, Any]: return asdict(self)
