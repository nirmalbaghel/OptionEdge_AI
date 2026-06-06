
from __future__ import annotations
from dataclasses import dataclass, asdict, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List

class SelfGovernanceMode(str, Enum):
    OFF = "OFF"
    ADVISORY = "ADVISORY"
    PAPER_GATE = "PAPER_GATE"
    LIVE_GATE = "LIVE_GATE"
    FAIL_CLOSED = "FAIL_CLOSED"

class SystemTradingMode(str, Enum):
    NORMAL = "NORMAL"
    CAUTION = "CAUTION"
    DEFENSIVE = "DEFENSIVE"
    PAUSED = "PAUSED"
    EMERGENCY = "EMERGENCY"

@dataclass(frozen=True)
class GovernanceSignal:
    name: str
    severity: str
    value: Any = ""
    threshold: Any = ""
    reason: str = ""
    action: str = "OBSERVE"
    source: str = "SELF_GOVERNANCE"
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

@dataclass(frozen=True)
class SelfGovernanceDecision:
    approved: bool
    status: str
    configured_mode: str
    system_mode: str
    action: str
    trade_permission: str
    size_multiplier: float
    strategy_scope: str
    reason: str
    plain_english_summary: str
    next_action: str
    anti_tradeless_guard: str = "ACTIVE"
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    signals: List[GovernanceSignal] = field(default_factory=list)
    metrics: Dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["signals"] = [s.to_dict() if hasattr(s, "to_dict") else dict(s) for s in self.signals]
        out.update(self.metrics or {})
        return out
