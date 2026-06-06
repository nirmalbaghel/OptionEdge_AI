from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional


class CapitalDecisionStatus(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    BYPASSED = "BYPASSED"


@dataclass(frozen=True)
class CapitalDecision:
    status: CapitalDecisionStatus
    mode: str
    instrument: str
    symbol: str
    requested_lots: int
    approved_lots: int
    requested_quantity: int
    approved_quantity: int
    required_capital: float
    allowed_capital_per_trade: float
    available_capital: float
    effective_capital: float
    configured_capital: float
    capital_buffer_amount: float
    post_trade_available_capital: float
    rejection_type: Optional[str] = None
    reason_code: Optional[str] = None
    reason_message: str = ""
    user_friendly_message: str = ""
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    @property
    def approved(self) -> bool:
        return self.status == CapitalDecisionStatus.APPROVED

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["status"] = self.status.value if hasattr(self.status, "value") else str(self.status)
        return data
