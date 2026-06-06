from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List


@dataclass
class PortfolioExposureRow:
    dimension: str
    key: str
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0
    capital_at_risk: float = 0.0
    quantity: float = 0.0
    heat_pct: float = 0.0
    concentration_pct: float = 0.0
    risk_status: str = "OK"
    explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PortfolioScenarioRow:
    scenario: str
    spot_shock_pct: float = 0.0
    iv_shock_pct: float = 0.0
    estimated_pnl: float = 0.0
    estimated_loss: float = 0.0
    portfolio_heat_after: float = 0.0
    status: str = "OK"
    explanation: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PortfolioRiskDecision:
    timestamp: str
    instrument: str
    strategy: str = ""
    approved: bool = True
    status: str = "APPROVED"
    action: str = "ALLOW"
    risk_mode: str = "NORMAL"
    portfolio_heat: float = 0.0
    max_portfolio_heat: float = 0.0
    capital_at_risk: float = 0.0
    capital_available: float = 0.0
    capital_used: float = 0.0
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0
    max_loss_estimate: float = 0.0
    gap_risk_1pct: float = 0.0
    gap_risk_2pct: float = 0.0
    vol_up_10pct_risk: float = 0.0
    vol_down_10pct_risk: float = 0.0
    same_expiry_concentration_pct: float = 0.0
    correlated_exposure_pct: float = 0.0
    max_daily_risk_pct: float = 0.0
    open_positions: int = 0
    daily_pnl: float = 0.0
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    exposure_rows: List[PortfolioExposureRow] = field(default_factory=list)
    scenario_rows: List[PortfolioScenarioRow] = field(default_factory=list)
    allocation: Dict[str, Any] = field(default_factory=dict)
    next_action: str = "Trade allowed if every downstream execution gate also passes."

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["exposure_rows"] = [x.to_dict() if hasattr(x, "to_dict") else x for x in self.exposure_rows]
        d["scenario_rows"] = [x.to_dict() if hasattr(x, "to_dict") else x for x in self.scenario_rows]
        return d


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")
