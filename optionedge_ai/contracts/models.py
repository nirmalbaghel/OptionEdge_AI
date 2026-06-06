from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from .enums import *

SCHEMA_VERSION = "7.4.3"

@dataclass(frozen=True)
class OptionLeg:
    instrument: str
    expiry: str
    strike: float
    option_type: OptionType
    transaction: TransactionType
    quantity: int
    price: Optional[float] = None
    delta: Optional[float] = None
    gamma: Optional[float] = None
    theta: Optional[float] = None
    vega: Optional[float] = None
    tradingsymbol: Optional[str] = None
    exchange: str = "NFO"
    instrument_token: Optional[int] = None
    lot_size: Optional[int] = None

    @property
    def symbol_hint(self) -> str:
        if self.tradingsymbol:
            return f"{self.exchange}:{self.tradingsymbol}"
        return f"{self.instrument}-{self.expiry}-{int(self.strike)}-{self.option_type.value}"

    def with_broker_symbol(self, tradingsymbol: str, exchange: str = "NFO", instrument_token: Optional[int] = None, lot_size: Optional[int] = None) -> "OptionLeg":
        return OptionLeg(self.instrument, self.expiry, self.strike, self.option_type, self.transaction, self.quantity, self.price, self.delta, self.gamma, self.theta, self.vega, tradingsymbol, exchange, instrument_token, lot_size)

    def with_price_and_greeks(self, price: float | None = None, delta: float | None = None, gamma: float | None = None, theta: float | None = None, vega: float | None = None) -> "OptionLeg":
        return OptionLeg(self.instrument, self.expiry, self.strike, self.option_type, self.transaction, self.quantity, self.price if price is None else price, self.delta if delta is None else delta, self.gamma if gamma is None else gamma, self.theta if theta is None else theta, self.vega if vega is None else vega, self.tradingsymbol, self.exchange, self.instrument_token, self.lot_size)

@dataclass
class MarketSnapshot:
    timestamp: datetime
    instrument: str
    spot_price: float
    future_price: Optional[float] = None
    vix: Optional[float] = None
    day_open: Optional[float] = None
    day_high: Optional[float] = None
    day_low: Optional[float] = None
    volume_score: float = 50.0
    breadth_score: float = 50.0
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class OptionChainSnapshot:
    timestamp: datetime
    instrument: str
    expiry: str
    spot_price: float
    strikes: List[Dict[str, Any]]
    pcr: Optional[float] = None
    max_pain: Optional[float] = None
    liquidity_score: float = 50.0
    spread_score: float = 50.0
    oi_score: float = 50.0
    atm_strike: Optional[float] = None
    ce_oi_wall: Optional[float] = None
    pe_oi_wall: Optional[float] = None
    stale_rows: int = 0
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class GreeksSnapshot:
    iv: float
    delta: float
    gamma: float
    theta: float
    vega: float
    rho: float = 0.0
    charm: float = 0.0
    vanna: float = 0.0

@dataclass
class ChainIntelligenceSnapshot:
    """Institutional option-chain derived intelligence.

    This snapshot is intentionally compact and serializable; detailed strike-level
    values are stored in metadata/rank tables for logs and replay.
    """
    oi_velocity_score: float = 0.0
    volume_oi_anomaly_score: float = 0.0
    depth_imbalance_score: float = 0.0
    liquidity_rank_quality: float = 0.0
    expiry_comparison_score: float = 0.0
    call_put_skew_score: float = 0.0
    zone_strength_score: float = 0.0
    support_resistance_confidence: float = 0.0
    writing_unwinding_score: float = 0.0
    dealer_gamma_exposure: float = 0.0
    expected_move_low: Optional[float] = None
    expected_move_high: Optional[float] = None
    compression_expansion_state: str = "UNKNOWN"
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class GreeksSurfaceSnapshot:
    """Full-chain and portfolio-aware Greeks/IV surface output."""
    timestamp: datetime
    instrument: str
    spot_reference: float
    forward_reference: float
    expiry_surfaces: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0
    net_rho: float = 0.0
    net_charm: float = 0.0
    net_vanna: float = 0.0
    gamma_exposure_map: List[Dict[str, Any]] = field(default_factory=list)
    scenario_results: List[Dict[str, Any]] = field(default_factory=list)
    quality_score: float = 0.0
    warnings: List[str] = field(default_factory=list)


@dataclass
class ChartPatternSignal:
    pattern_name: str
    pattern_group: str
    timeframe: str
    direction: str  # BULLISH | BEARISH | NEUTRAL
    confidence: float
    trigger_level: Optional[float] = None
    invalidation_level: Optional[float] = None
    target_level: Optional[float] = None
    volume_confirmed: bool = False
    vwap_confirmed: bool = False
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class ChartIntelligenceSnapshot:
    timestamp: datetime
    instrument: str
    final_direction: str = "NEUTRAL"
    chart_score: float = 0.0
    confidence: float = 0.0
    mtf_alignment_score: float = 0.0
    breakout_score: float = 0.0
    retest_score: float = 0.0
    support_resistance_score: float = 0.0
    vwap_score: float = 0.0
    volume_score: float = 0.0
    invalidation_level: Optional[float] = None
    target_level: Optional[float] = None
    approved: bool = False
    signals: List[ChartPatternSignal] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

@dataclass
class VolatilitySnapshot:
    realized_vol: float
    implied_vol: float
    iv_rank: float
    iv_percentile: float
    skew_score: float
    expected_move_pct: float
    volatility_state: str

@dataclass
class NewsEventSnapshot:
    timestamp: datetime
    high_impact_nearby: bool
    event_score: float
    active_events: List[Dict[str, Any]] = field(default_factory=list)
    headline_risk: float = 0.0

@dataclass
class RegimeSnapshot:
    timestamp: datetime
    primary_regime: MarketRegime
    confidence: float
    trend_score: float
    range_score: float
    volatility_score: float
    chop_score: float
    reasons: List[str] = field(default_factory=list)
    time_segment: str = "UNKNOWN"

@dataclass
class StrategyProfile:
    name: str
    family: StrategyFamily
    best_regimes: List[MarketRegime]
    avoid_regimes: List[MarketRegime]
    risk_type: str
    description: str
    min_rr: float = 1.3
    needs_greeks: bool = True
    needs_oi: bool = True
    supports_intraday: bool = True
    allows_short_gamma: bool = True

@dataclass
class StrategyCandidate:
    profile: StrategyProfile
    score: float
    reasons: List[str]
    penalties: List[str] = field(default_factory=list)
    score_breakdown: Dict[str, float] = field(default_factory=dict)
    raw_score: float = 0.0
    normalized_score: float = 0.0
    adjusted_score: float = 0.0
    final_trade_score: float = 0.0
    rank: int = 0
    eligibility_status: str = "ELIGIBLE"
    rejection_stage: str = "NONE"
    primary_reject_reason: str = ""
    secondary_reject_reasons: List[str] = field(default_factory=list)
    rejection_severity: str = ""
    human_explanation: str = ""
    mtf_candles: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)

@dataclass
class StrikeSelectionResult:
    strategy_name: str
    expiry: str
    legs: List[OptionLeg]
    liquidity_score: float
    spread_cost_score: float
    reason: str
    rejected_strikes: List[Dict[str, Any]] = field(default_factory=list)

@dataclass
class ChargesEstimate:
    brokerage: float = 0.0
    stt: float = 0.0
    exchange_txn: float = 0.0
    sebi: float = 0.0
    gst: float = 0.0
    stamp: float = 0.0
    total: float = 0.0

@dataclass
class RiskRewardResult:
    max_profit: Optional[float]
    max_loss: Optional[float]
    rr_ratio: float
    breakevens: List[float]
    probability_of_profit: float
    expected_value: float
    approved: bool
    reason: str
    net_expected_value: float = 0.0
    charges: ChargesEstimate = field(default_factory=ChargesEstimate)
    slippage_buffer: float = 0.0
    primary_reject_reason: str = ""
    secondary_reject_reasons: List[str] = field(default_factory=list)
    rejection_stage: str = "RISK_REWARD"
    rejection_severity: str = ""
    # v11.28.32 Professional POP / EV / Scenario Engine audit fields.
    expected_r: float = 0.0
    cost_adjusted_rr: float = 0.0
    probability_of_max_loss: float = 0.0
    probability_of_50pct_loss: float = 0.0
    probability_of_target_hit: float = 0.0
    probability_of_stop_hit: float = 0.0
    p5_payoff: float = 0.0
    p50_payoff: float = 0.0
    p95_payoff: float = 0.0
    tail_risk_score: float = 0.0
    distribution_quality: float = 0.0
    theta_decay_adjusted_ev: float = 0.0
    iv_crush_adjusted_ev: float = 0.0
    slippage_adjusted_ev: float = 0.0
    bid_ask_cost_adjusted_ev: float = 0.0
    same_day_theta_dominance: bool = False
    expected_move_low: float = 0.0
    expected_move_high: float = 0.0
    scenario_report: Dict[str, Any] = field(default_factory=dict)

@dataclass
class EntrySignal:
    approved: bool
    entry_type: str
    trigger_price: Optional[float]
    stop_loss: Optional[float]
    target: Optional[float]
    trailing: Optional[Dict[str, Any]]
    reason: str
    invalidation: List[str] = field(default_factory=list)

@dataclass
class ExitSignal:
    should_exit: bool
    exit_reason: str
    exit_price: Optional[float] = None
    priority: str = "NORMAL"

@dataclass
class ExitPlan:
    stop_rules: List[Dict[str, Any]] = field(default_factory=list)
    target_rules: List[Dict[str, Any]] = field(default_factory=list)
    time_rules: List[Dict[str, Any]] = field(default_factory=list)
    risk_rules: List[Dict[str, Any]] = field(default_factory=list)
    adjustment_rules: List[Dict[str, Any]] = field(default_factory=list)

@dataclass
class PortfolioRiskSnapshot:
    net_delta: float = 0.0
    net_gamma: float = 0.0
    net_theta: float = 0.0
    net_vega: float = 0.0
    margin_used: float = 0.0
    margin_available: float = 0.0
    open_positions: int = 0
    daily_pnl: float = 0.0
    approved: bool = True
    reasons: List[str] = field(default_factory=list)
    # v11.28.37 Portfolio Risk & Greeks Command Center fields. These are
    # populated from the same engine in PAPER and LIVE and serialized into
    # risk/portfolio_risk dashboard logs without relying on fake data.
    status: str = "APPROVED"
    action: str = "ALLOW"
    risk_mode: str = "NORMAL"
    portfolio_heat: float = 0.0
    max_portfolio_heat: float = 0.0
    capital_at_risk: float = 0.0
    capital_available: float = 0.0
    capital_used: float = 0.0
    max_loss_estimate: float = 0.0
    gap_risk_1pct: float = 0.0
    gap_risk_2pct: float = 0.0
    vol_up_10pct_risk: float = 0.0
    vol_down_10pct_risk: float = 0.0
    same_expiry_concentration_pct: float = 0.0
    correlated_exposure_pct: float = 0.0
    max_daily_risk_pct: float = 0.0
    warnings: List[str] = field(default_factory=list)
    exposure_rows: List[Dict[str, Any]] = field(default_factory=list)
    scenario_rows: List[Dict[str, Any]] = field(default_factory=list)
    allocation: Dict[str, Any] = field(default_factory=dict)
    next_action: str = ""

    @classmethod
    def not_evaluated(cls, reason: str, *, action: str = "BLOCK") -> "PortfolioRiskSnapshot":
        """Return an explicit non-approved risk snapshot for fail-closed/no-strategy paths.

        The default snapshot remains backward compatible for older callers, but
        decision paths that did not reach real portfolio/capital evaluation must
        use this helper so dashboards never display APPROVED/ALLOW for synthetic
        timeout, data-unsafe, or no-approved-strategy decisions.
        """
        return cls(
            approved=False,
            reasons=[str(reason or "NOT_EVALUATED")],
            status="NOT_EVALUATED",
            action=action,
            risk_mode="NOT_EVALUATED",
            warnings=[str(reason or "NOT_EVALUATED")],
            next_action=str(reason or "NOT_EVALUATED"),
        )

    @classmethod
    def blocked(cls, reason: str) -> "PortfolioRiskSnapshot":
        return cls.not_evaluated(reason, action="BLOCK")

@dataclass
class ExecutionPlan:
    mode: TradingMode
    strategy_name: str
    instrument: str
    legs: List[OptionLeg]
    order_type: OrderType
    product: str
    entry: EntrySignal
    risk_reward: RiskRewardResult
    remarks: List[str] = field(default_factory=list)
    exit_plan: ExitPlan = field(default_factory=ExitPlan)
    decision_id: str = ""

@dataclass
class StrategyDecision:
    timestamp: datetime
    status: DecisionStatus
    instrument: str
    selected_strategy: Optional[str]
    final_score: float
    regime: RegimeSnapshot
    candidates: List[StrategyCandidate]
    strike_selection: Optional[StrikeSelectionResult]
    risk_reward: Optional[RiskRewardResult]
    execution_plan: Optional[ExecutionPlan]
    reasons: List[str]
    schema_version: str = SCHEMA_VERSION
    decision_id: str = ""
    market_snapshot_id: str = ""
    option_chain_snapshot_id: str = ""
    data_source: str = "UNKNOWN"
    risk_snapshot: PortfolioRiskSnapshot = field(default_factory=PortfolioRiskSnapshot)
    chart_snapshot: ChartIntelligenceSnapshot = field(default_factory=lambda: ChartIntelligenceSnapshot(datetime.now(), "UNKNOWN"))
    professional_context: Any = None
    primary_reject_reason: str = ""
    secondary_reject_reasons: List[str] = field(default_factory=list)
    rejection_stage: str = ""
    rejection_severity: str = ""
    final_action: str = ""
    human_explanation: str = ""
    mtf_candles: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    decision_intelligence: Dict[str, Any] = field(default_factory=dict)
    # v11.28.101: selected_strategy must never be null/ambiguous in audit rows.
    # When no strategy is approved, selected_strategy stores the best rejected
    # candidate or NO_STRATEGY_CANDIDATE while approval fields make clear that
    # execution is still blocked.
    selected_strategy_source: str = "UNKNOWN"
    strategy_approval_status: str = "UNKNOWN"
    approved_executable_strategy: str = ""
    best_rejected_strategy: str = ""
    final_trade_status: str = ""
    strategy_rejection_matrix: List[Dict[str, Any]] = field(default_factory=list)
    # v11.28.139: authoritative decision/scan health truth payloads.  These
    # are backward-compatible optional dicts so existing dashboards/reports can
    # continue using legacy fields while new code reads immutable truth records.
    decision_truth: Dict[str, Any] = field(default_factory=dict)
    scan_health_truth: Dict[str, Any] = field(default_factory=dict)

@dataclass
class TradeLogRecord:
    trade_id: str
    timestamp: datetime
    instrument: str
    strategy: str
    mode: TradingMode
    legs: List[OptionLeg]
    entry_price: Optional[float]
    stop_loss: Optional[float]
    target: Optional[float]
    quantity: int
    rr_ratio: float
    status: str
    exit_price: Optional[float] = None
    exit_reason: Optional[str] = None
    gross_pnl: Optional[float] = None
    net_pnl: Optional[float] = None
    slippage: Optional[float] = None
    schema_version: str = SCHEMA_VERSION
    decision_id: str = ""
    snapshot_id: str = ""
    mae: Optional[float] = None
    mfe: Optional[float] = None
    trade_signature: str = ""
    exposure_signature: str = ""
    direction: str = ""
    strategy_family: str = ""
    # v11.28.103 PAPER lifecycle truth fields. These are optional for backward
    # compatibility but populated by PaperExecutor when a paper trade is opened
    # from approved executable spread truth.
    expiry: str = ""
    leg_details: List[Dict[str, Any]] = field(default_factory=list)
    entry_spread_value: Optional[float] = None
    current_spread_value: Optional[float] = None
    sl_spread_value: Optional[float] = None
    target_spread_value: Optional[float] = None
    max_profit: Optional[float] = None
    max_loss: Optional[float] = None
    capital_blocked: float = 0.0
    capital_released: float = 0.0
    requested_quantity: int = 0
    approved_quantity: int = 0
    final_trade_quantity: int = 0
    spread_quantity: int = 0
    remaining_quantity: int = 0
    protection_status: str = "UNKNOWN"
    fill_verified: str = "UNKNOWN"
    sl_verified: str = "UNKNOWN"
    target_verified: str = "UNKNOWN"
    pnl_reliability: str = "UNKNOWN"
    booked_pnl: Optional[float] = None
    unrealized_pnl: Optional[float] = None
    lifecycle_state: str = "UNKNOWN"
    lifecycle_diagnostics: Dict[str, Any] = field(default_factory=dict)


def to_flat_dict(obj: Any) -> Dict[str, Any]:
    """Serialize dataclasses/enums into CSV-safe dictionary."""
    def convert(x: Any) -> Any:
        if isinstance(x, Enum):
            return x.value
        if isinstance(x, datetime):
            return x.isoformat()
        if hasattr(x, "__dataclass_fields__"):
            return {k: convert(v) for k, v in asdict(x).items()}
        if isinstance(x, list):
            return [convert(i) for i in x]
        if isinstance(x, dict):
            return {k: convert(v) for k, v in x.items()}
        return x
    data = convert(obj)
    return data if isinstance(data, dict) else {"value": data}
