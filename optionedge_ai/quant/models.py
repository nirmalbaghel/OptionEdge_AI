from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class DistributionScenario:
    spot: float
    weight: float
    payoff: float
    return_pct: float
    terminal_z: float = 0.0
    tag: str = "BASE"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TransactionCostEstimate:
    entry_turnover: float
    exit_turnover_estimate: float
    brokerage_and_taxes: float
    bid_ask_cost: float
    slippage_cost: float
    impact_cost: float
    total_cost: float
    cost_per_unit: float
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScenarioProbabilityReport:
    instrument: str
    strategy: str
    spot: float
    approved: bool
    status: str
    severity: str
    probability_of_profit: float
    expected_value: float
    expected_r: float
    cost_adjusted_rr: float
    probability_of_max_loss: float
    probability_of_50pct_loss: float
    probability_of_target_hit: float
    probability_of_stop_hit: float
    p5_payoff: float
    p50_payoff: float
    p95_payoff: float
    max_profit: float
    max_loss: float
    tail_risk_score: float
    distribution_quality: float
    theta_decay_adjusted_ev: float
    iv_crush_adjusted_ev: float
    slippage_adjusted_ev: float
    bid_ask_cost_adjusted_ev: float
    same_day_theta_dominance: bool
    expected_move_low: float
    expected_move_high: float
    primary_reason: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    costs: Dict[str, Any] = field(default_factory=dict)
    scenario_samples: List[Dict[str, Any]] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def blocked(cls, instrument: str, strategy: str, spot: float, reason: str, warnings: Optional[List[str]] = None) -> "ScenarioProbabilityReport":
        return cls(
            instrument=instrument,
            strategy=strategy,
            spot=float(spot or 0.0),
            approved=False,
            status="BLOCKED",
            severity="BLOCK",
            probability_of_profit=0.0,
            expected_value=0.0,
            expected_r=0.0,
            cost_adjusted_rr=0.0,
            probability_of_max_loss=1.0,
            probability_of_50pct_loss=1.0,
            probability_of_target_hit=0.0,
            probability_of_stop_hit=1.0,
            p5_payoff=0.0,
            p50_payoff=0.0,
            p95_payoff=0.0,
            max_profit=0.0,
            max_loss=0.0,
            tail_risk_score=100.0,
            distribution_quality=0.0,
            theta_decay_adjusted_ev=0.0,
            iv_crush_adjusted_ev=0.0,
            slippage_adjusted_ev=0.0,
            bid_ask_cost_adjusted_ev=0.0,
            same_day_theta_dominance=True,
            expected_move_low=0.0,
            expected_move_high=0.0,
            primary_reason=reason,
            reasons=[reason],
            warnings=warnings or [],
            diagnostics={"blocked_reason": reason},
        )
