from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from optionedge_ai.contracts.models import SCHEMA_VERSION


def _json_safe(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if hasattr(value, "__dataclass_fields__"):
        return {k: _json_safe(v) for k, v in asdict(value).items()}
    if isinstance(value, list):
        return [_json_safe(v) for v in value]
    if isinstance(value, tuple):
        return [_json_safe(v) for v in value]
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    return value


@dataclass
class LegPriceSourceProof:
    """Proof-only audit row for the price source attached to an option leg.

    Phase 1A deliberately does not change approval behavior.  The purpose is to
    expose whether existing downstream engines are receiving executable bid/ask,
    midpoint, LTP, last-known, or missing prices.
    """

    instrument: str
    expiry: str
    strike: float
    option_type: str
    transaction: str
    quantity: int
    price_source: str = "UNKNOWN"  # BID_ASK | MIDPOINT | LTP | LAST_KNOWN | MISSING | UNKNOWN
    reference_price: Optional[float] = None
    bid: Optional[float] = None
    ask: Optional[float] = None
    bid_qty: Optional[float] = None
    ask_qty: Optional[float] = None
    ltp: Optional[float] = None
    spread_width_abs: Optional[float] = None
    spread_width_pct: Optional[float] = None
    executable_bid_ask_available: bool = False
    midpoint_price_available: bool = False
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return _json_safe(self)


@dataclass
class RRInputProof:
    input_source: str = "UNKNOWN"  # EXECUTABLE_BID_ASK | MIDPOINT | LTP | PROXY | UNKNOWN
    executable_rr_available: bool = False
    rr_ratio: Optional[float] = None
    expected_value: Optional[float] = None
    probability_of_profit: Optional[float] = None
    cost_adjusted_rr: Optional[float] = None
    bid_ask_cost_adjusted_ev: Optional[float] = None
    slippage_adjusted_ev: Optional[float] = None
    reason: str = ""
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return _json_safe(self)


@dataclass
class SpreadValueProof:
    value_source: str = "UNAVAILABLE"  # TRUE_LONG_BID_SHORT_ASK | ENTRY_CURRENT_SPREAD_FIELDS | FALLBACK_SINGLE_LEG | STALE_LAST_KNOWN | UNAVAILABLE
    entry_spread_value: Optional[float] = None
    current_spread_value: Optional[float] = None
    spread_loss_pct: Optional[float] = None
    spread_profit_pct: Optional[float] = None
    true_liquidation_value_available: bool = False
    used_fallback: bool = False
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return _json_safe(self)


@dataclass
class BacktestModeProof:
    mode: str = "NOT_BACKTEST"
    production_path_used: bool = False
    exact_option_premium_used: bool = False
    option_chain_snapshot_used: bool = False
    missing_data_impact: str = ""
    warning: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return _json_safe(self)


@dataclass
class DecisionLatencySummary:
    total_decision_ms: float = 0.0
    slowest_stage: str = "NONE"
    slowest_stage_ms: float = 0.0
    sla_status: str = "OK"  # OK | WARN | BREACH
    stage_timings_ms: Dict[str, float] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return _json_safe(self)


@dataclass
class StrategyDecisionTruth:
    schema_version: str = SCHEMA_VERSION
    symbol: str = ""
    mode: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())
    decision_id: str = ""
    market_view: str = "UNKNOWN"
    tradable_opportunity_status: str = "UNKNOWN"
    tradability_score: Optional[float] = None
    direction_score: Optional[float] = None
    trend_maturity_status: str = "UNKNOWN"
    late_entry_reject_reasons: List[str] = field(default_factory=list)
    pullback_retest_wait_reason: str = ""
    selected_strategy: Optional[str] = None
    selected_expiry: Optional[str] = None
    expiry_source: str = "UNKNOWN"
    selected_strikes: List[Dict[str, Any]] = field(default_factory=list)
    strike_source: str = "UNKNOWN"
    spread_width: Optional[float] = None
    leg_price_source: str = "UNKNOWN"
    midpoint_price_available: bool = False
    executable_bid_ask_available: bool = False
    executable_rr_available: bool = False
    rr_input_source: str = "UNKNOWN"
    pop_ev_input_source: str = "UNKNOWN"
    premium_risk_status: str = "UNKNOWN"
    theta_risk_status: str = "UNKNOWN"
    late_entry_status: str = "UNKNOWN"
    spread_value_truth_status: str = "UNKNOWN"
    executable_liquidation_value: Optional[float] = None
    executable_close_cost: Optional[float] = None
    spread_loss_pct: Optional[float] = None
    spread_profit_pct: Optional[float] = None
    exit_truth_state: str = "UNKNOWN"
    exit_required: bool = False
    exit_reason: str = ""
    unsafe_position_reason: str = ""
    protection_status: str = "UNKNOWN"
    fill_verification_status: str = "UNKNOWN"
    next_exit_action: str = ""
    backtest_mode: str = "NOT_BACKTEST"
    backtest_truth_mode: str = "NOT_BACKTEST"
    production_path_used: bool = False
    exact_option_premium_used: bool = False
    option_chain_snapshot_used: bool = False
    executable_bid_ask_used: bool = False
    missing_data_impact: str = ""
    primary_loss_reason: str = ""
    secondary_loss_reasons: List[str] = field(default_factory=list)
    loss_attribution_confidence: Optional[float] = None
    loss_attribution_evidence: List[str] = field(default_factory=list)
    next_fix_area: str = ""
    decision_latency_summary: Dict[str, Any] = field(default_factory=dict)
    rejection_stage: str = ""
    final_decision: str = ""
    next_action: str = ""
    warnings: List[str] = field(default_factory=list)
    leg_price_proofs: List[Dict[str, Any]] = field(default_factory=list)
    rr_input_proof: Dict[str, Any] = field(default_factory=dict)
    spread_value_proof: Dict[str, Any] = field(default_factory=dict)
    backtest_mode_proof: Dict[str, Any] = field(default_factory=dict)
    executable_pricing: Dict[str, Any] = field(default_factory=dict)
    expiry_candidate_table: List[Dict[str, Any]] = field(default_factory=list)
    selected_expiry_score: Optional[float] = None
    rejected_expiries: List[Dict[str, Any]] = field(default_factory=list)
    strike_candidate_ranking: List[Dict[str, Any]] = field(default_factory=list)
    selected_candidate_reason: str = ""
    rejected_strike_combinations: List[Dict[str, Any]] = field(default_factory=list)
    fair_midpoint_price: Optional[float] = None
    executable_entry_price: Optional[float] = None
    executable_exit_liquidation_price: Optional[float] = None
    midpoint_rr: Optional[float] = None
    executable_rr: Optional[float] = None

    def to_dict(self) -> Dict[str, Any]:
        return _json_safe(self)
