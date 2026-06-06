from __future__ import annotations
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Any, Dict, List

@dataclass(frozen=True)
class BrokerTruthDifference:
    severity: str
    diff_type: str
    instrument: str
    internal_value: Any = ""
    broker_value: Any = ""
    action: str = "REVIEW"
    reason: str = ""
    trade_id: str = ""
    order_id: str = ""
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass(frozen=True)
class BrokerTruthReport:
    approved: bool
    status: str
    score: float
    action: str
    reason: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    differences: List[BrokerTruthDifference] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["differences"] = [d.to_dict() if hasattr(d, "to_dict") else dict(d) for d in self.differences]
        return out
