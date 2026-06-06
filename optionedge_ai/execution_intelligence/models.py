from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class ExecutionStyle(str, Enum):
    PASSIVE_LIMIT = "PASSIVE_LIMIT"
    MID_LIMIT = "MID_LIMIT"
    AGGRESSIVE_LIMIT = "AGGRESSIVE_LIMIT"
    EMERGENCY_MARKET = "EMERGENCY_MARKET"
    BLOCKED = "BLOCKED"


@dataclass(frozen=True)
class LegMarketQuality:
    instrument: str
    tradingsymbol: str
    transaction: str
    quantity: int
    reference_price: float
    bid: Optional[float] = None
    ask: Optional[float] = None
    bid_qty: int = 0
    ask_qty: int = 0
    quote_age_seconds: Optional[float] = None
    spread_pct: float = 0.0
    depth_ratio: float = 0.0
    impact_cost_pct: float = 0.0
    fill_probability: float = 0.0
    quality_score: float = 0.0
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SmartExecutionDecision:
    timestamp: str
    decision_id: str
    instrument: str
    strategy: str
    approved: bool
    status: str
    execution_style: str
    expected_fill_price: float
    fair_spread_price: float
    expected_slippage_pct: float
    fill_probability: float
    impact_cost_pct: float
    quality_score: float
    retry_budget: int
    slice_count: int
    order_type: str
    reason: str
    reasons: List[str] = field(default_factory=list)
    leg_quality: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExecutionQualityReport:
    timestamp: str
    decision_id: str
    trade_id: str
    instrument: str
    strategy: str
    status: str
    execution_style: str
    expected_fill_price: float
    actual_fill_price: Optional[float]
    slippage_pct: Optional[float]
    fill_quality_score: float
    retry_count: int = 0
    partial_fill_status: str = "UNKNOWN"
    leg_repair_status: str = "NOT_REQUIRED"
    order_ids: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
