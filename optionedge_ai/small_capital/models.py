from __future__ import annotations
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Any, Dict

@dataclass(frozen=True)
class SmallCapitalDecision:
    approved: bool
    status: str
    mode: str
    strategy: str
    capital_efficiency_score: float
    capital_required: float
    available_capital: float
    max_risk_allowed: float
    suggested_lots: int
    suggested_quantity: int
    opportunity_band: str
    action: str
    reason: str
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    strategy_rank_score: float = 0.0
    same_day_status: str = "NOT_EVALUATED"
    premium_pricing_status: str = "NOT_EVALUATED"
    exposure_status: str = "NOT_EVALUATED"
    paper_shadow_track: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
