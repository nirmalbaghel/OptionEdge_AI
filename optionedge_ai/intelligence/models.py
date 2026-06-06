from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class IntelligenceCheck:
    name: str
    approved: bool = True
    action: str = "ALLOW"  # ALLOW | WATCH | WAIT | REJECT | NO_TRADE | REDUCE_SIZE
    score: float = 0.0
    severity: str = "INFO"  # INFO | WARN | BLOCK
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TradeIntelligenceDecision:
    timestamp: datetime
    instrument: str
    strategy_name: Optional[str]
    approved: bool
    action: str
    trade_quality_score: float
    hard_reject_reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    checks: List[IntelligenceCheck] = field(default_factory=list)
    recommended_action: str = "NO_TRADE"
    position_size_hint: str = "NONE"
    explanation: str = ""
    dashboard_summary: Dict[str, Any] = field(default_factory=dict)

    @property
    def primary_reason(self) -> str:
        if self.hard_reject_reasons:
            return self.hard_reject_reasons[0]
        if self.warnings:
            return self.warnings[0]
        return self.explanation or "Trade intelligence approved"

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["timestamp"] = self.timestamp.isoformat()
        data["checks"] = [c.to_dict() for c in self.checks]
        return data
