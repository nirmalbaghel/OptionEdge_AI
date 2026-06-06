from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ConfluenceConfig:
    min_approval_score: float = 68.0
    hard_block_score: float = 35.0
    call_writing_block_threshold: float = 62.0
    put_writing_block_threshold: float = 62.0
    covering_only_penalty: float = 18.0
    trap_risk_block_threshold: float = 70.0
    missing_data_penalty: float = 12.0


@dataclass
class ZoneOIFlowConfluenceResult:
    symbol: str
    status: str
    zone_oi_agreement: str
    vwap_cpr_pivot_agreement: str
    trap_risk: str
    trap_risk_score: float
    entry_quality: str
    target_quality: str
    final_confidence_impact: float
    decision_impact: str
    why_approved: list[str] = field(default_factory=list)
    why_rejected: list[str] = field(default_factory=list)
    why_waiting: list[str] = field(default_factory=list)
    exit_escalation_reason: str = ""
    warnings: list[str] = field(default_factory=list)
    # Patch 2: intraday context + volume/order-flow + trap/fakeout field contract
    cpr_state: str = "UNKNOWN"
    cpr_width_type: str = "UNKNOWN"
    cpr_breakout_status: str = "UNKNOWN"
    pivot_context: str = "UNKNOWN"
    vwap_state: str = "UNKNOWN"
    vwap_slope: str = "UNKNOWN"
    opening_range_status: str = "UNKNOWN"
    gap_playbook: str = "UNKNOWN"
    market_profile_state: str = "UNKNOWN"
    poc_vah_val_context: str = "UNKNOWN"
    day_type: str = "UNKNOWN"
    intraday_context_data_quality: str = "UNKNOWN"
    intraday_context_decision_impact: str = "NEUTRAL"
    volume_expansion_status: str = "UNKNOWN"
    volume_dryup_status: str = "UNKNOWN"
    absorption_status: str = "UNKNOWN"
    aggressive_flow_proxy: str = "UNKNOWN"
    delta_proxy_divergence: str = "UNKNOWN"
    volume_climax_status: str = "UNKNOWN"
    low_volume_breakout_warning: str = "NO"
    order_flow_proxy_confidence: float = 0.0
    order_flow_data_quality: str = "UNKNOWN"
    order_flow_decision_impact: str = "NEUTRAL"
    trap_type: str = "UNKNOWN"
    fake_breakout_status: str = "UNKNOWN"
    fake_breakdown_status: str = "UNKNOWN"
    stop_hunt_status: str = "UNKNOWN"
    failed_orb_status: str = "UNKNOWN"
    failed_vwap_status: str = "UNKNOWN"
    failed_cpr_status: str = "UNKNOWN"
    covering_chase_risk: str = "UNKNOWN"
    trap_confidence: float = 0.0
    trap_decision_impact: str = "NEUTRAL"
    trap_explanation: list[str] = field(default_factory=list)

    # Patch 3: premium/risk/expiry/exit governance field contract
    premium_trap_status: str = "UNKNOWN"
    premium_expensive_status: str = "UNKNOWN"
    theta_decay_risk: str = "UNKNOWN"
    iv_crush_risk: str = "UNKNOWN"
    liquidity_premium_risk: str = "UNKNOWN"
    zone_distance_risk: str = "UNKNOWN"
    rr_to_next_zone_risk: str = "UNKNOWN"
    premium_decision_impact: str = "NEUTRAL"
    premium_trap_explanation: list[str] = field(default_factory=list)
    expiry_risk_status: str = "UNKNOWN"
    same_day_expiry_risk: str = "UNKNOWN"
    near_expiry_theta_gamma_risk: str = "UNKNOWN"
    expiry_adjustment_risk_detail: str = "UNKNOWN"
    max_pain_context: str = "UNPUBLISHED"
    expiry_decision_impact: str = "NEUTRAL"
    expiry_risk_explanation: list[str] = field(default_factory=list)
    spread_value_health: str = "UNKNOWN"
    spread_collapse_pct: float = 0.0
    hard_spread_sl_status: str = "UNKNOWN"
    stale_price_exit_block: str = "UNKNOWN"
    broker_truth_exit_precedence: str = "ENFORCED"
    protection_truth_status: str = "UNKNOWN"
    exit_decision_impact: str = "NEUTRAL"
    strategy_risk_governance_status: str = "UNKNOWN"
    short_premium_restriction: str = "UNKNOWN"
    broker_margin_truth_status: str = "UNKNOWN"
    max_loss_truth_status: str = "UNKNOWN"
    small_capital_guard_status: str = "UNKNOWN"
    strategy_risk_decision_impact: str = "NEUTRAL"
    strategy_risk_explanation: list[str] = field(default_factory=list)

    # Patch 4: max-pain / VIX / volatility / advanced context field contract
    max_pain_status: str = "UNPUBLISHED"
    max_pain_value: float | None = None
    distance_from_max_pain: float | None = None
    max_pain_reliability: float = 0.0
    writer_defense_zone: str = "UNKNOWN"
    expiry_magnet_warning: str = "NO"
    max_pain_drift: str = "UNKNOWN"
    max_pain_decision_impact: str = "NEUTRAL"
    max_pain_explanation: list[str] = field(default_factory=list)
    india_vix_status: str = "INSUFFICIENT_DATA"
    india_vix_value: float | None = None
    vix_regime: str = "INSUFFICIENT_DATA"
    vix_spike_status: str = "UNKNOWN"
    vix_cooldown_status: str = "UNKNOWN"
    vix_source_reliability: float = 0.0
    iv_vs_vix_divergence: str = "UNKNOWN"
    vix_decision_impact: str = "NEUTRAL"
    vix_explanation: list[str] = field(default_factory=list)
    realized_volatility_state: str = "INSUFFICIENT_DATA"
    iv_compression_status: str = "UNKNOWN"
    volatility_compression_score: float = 0.0
    breakout_readiness: str = "UNKNOWN"
    volatility_expansion_status: str = "UNKNOWN"
    fake_breakout_volatility_risk: str = "UNKNOWN"
    volatility_decision_impact: str = "NEUTRAL"
    volatility_explanation: list[str] = field(default_factory=list)
    advanced_context_status: str = "INSUFFICIENT_DATA"
    advanced_context_score: float = 50.0
    advanced_context_decision_impact: str = "NEUTRAL"
    advanced_context_why_approved: list[str] = field(default_factory=list)
    advanced_context_why_rejected: list[str] = field(default_factory=list)
    advanced_context_why_waiting: list[str] = field(default_factory=list)
    advanced_context_data_quality: str = "INSUFFICIENT"
    metrics: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
