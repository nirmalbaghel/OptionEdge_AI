from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import collect_dummy_paths, flatten_keys


PATCH_FIELD_GROUPS: dict[str, set[str]] = {
    "zone": {"nearest_demand_zone", "nearest_supply_zone", "price_location", "zone_state", "zone_strength", "zone_freshness", "retest_count", "zone_flip_status", "zone_target", "zone_invalidation", "zone_rr", "zone_decision_impact"},
    "oi_flow": {"buildup_state", "options_flow_state", "call_writing_strength", "put_writing_strength", "call_unwinding_status", "put_unwinding_status", "call_short_covering", "put_short_covering", "oi_wall_shift", "covering_only_warning", "expiry_adjustment_risk", "oi_signal_conflict", "oi_data_quality"},
    "intraday": {"cpr_state", "cpr_width_type", "cpr_breakout_status", "pivot_context", "vwap_state", "vwap_slope", "opening_range_status", "gap_playbook", "market_profile_state", "poc_vah_val_context", "day_type", "intraday_context_data_quality", "intraday_context_decision_impact"},
    "order_flow_trap": {"volume_expansion_status", "volume_dryup_status", "absorption_status", "aggressive_flow_proxy", "delta_proxy_divergence", "volume_climax_status", "low_volume_breakout_warning", "order_flow_proxy_confidence", "order_flow_data_quality", "order_flow_decision_impact", "trap_type", "fake_breakout_status", "fake_breakdown_status", "stop_hunt_status", "failed_orb_status", "failed_vwap_status", "failed_cpr_status", "covering_chase_risk", "trap_confidence", "trap_decision_impact", "trap_explanation"},
    "risk_premium_exit": {"premium_trap_status", "premium_expensive_status", "theta_decay_risk", "iv_crush_risk", "liquidity_premium_risk", "zone_distance_risk", "rr_to_next_zone_risk", "premium_decision_impact", "premium_trap_explanation", "expiry_risk_status", "same_day_expiry_risk", "near_expiry_theta_gamma_risk", "expiry_adjustment_risk_detail", "max_pain_context", "expiry_decision_impact", "expiry_risk_explanation", "spread_value_health", "spread_collapse_pct", "hard_spread_sl_status", "stale_price_exit_block", "broker_truth_exit_precedence", "protection_truth_status", "exit_decision_impact", "strategy_risk_governance_status", "short_premium_restriction", "broker_margin_truth_status", "max_loss_truth_status", "small_capital_guard_status", "strategy_risk_decision_impact", "strategy_risk_explanation"},
    "advanced_context": {"max_pain_status", "max_pain_value", "distance_from_max_pain", "max_pain_reliability", "writer_defense_zone", "expiry_magnet_warning", "max_pain_drift", "max_pain_decision_impact", "max_pain_explanation", "india_vix_status", "india_vix_value", "vix_regime", "vix_spike_status", "vix_cooldown_status", "vix_source_reliability", "iv_vs_vix_divergence", "vix_decision_impact", "vix_explanation", "realized_volatility_state", "iv_compression_status", "volatility_compression_score", "breakout_readiness", "volatility_expansion_status", "fake_breakout_volatility_risk", "volatility_decision_impact", "volatility_explanation", "advanced_context_status", "advanced_context_score", "advanced_context_decision_impact", "advanced_context_why_approved", "advanced_context_why_rejected", "advanced_context_why_waiting", "advanced_context_data_quality"},
    "replay": {"candle_time", "zone_state_at_candle", "oi_state_at_candle", "options_flow_at_candle", "decision_impact_at_candle", "no_lookahead_source_time", "missed_trade_reason", "bad_trade_reason", "intraday_context_at_candle", "volume_order_flow_at_candle", "trap_state_at_candle", "premium_trap_at_candle", "expiry_risk_at_candle", "spread_value_exit_state_at_candle", "strategy_risk_state_at_candle", "max_pain_context_at_candle", "vix_regime_at_candle", "volatility_state_at_candle", "advanced_context_at_candle"},
}


@dataclass
class FieldContractValidationResult:
    status: str
    missing_fields: dict[str, list[str]] = field(default_factory=dict)
    dummy_value_paths: list[str] = field(default_factory=list)
    selected_symbol_filter_status: str = "UNKNOWN"
    explanation: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ZoneOIFlowFieldContractValidator:
    def __init__(self, *, require_all_patch_fields: bool = True, fail_on_dummy_values: bool = True) -> None:
        self.require_all_patch_fields = require_all_patch_fields
        self.fail_on_dummy_values = fail_on_dummy_values

    def validate(self, payload: dict[str, Any], *, selected_symbol: str = "ALL") -> FieldContractValidationResult:
        summary_keys = flatten_keys(payload.get("summary", [])) | flatten_keys(payload.get("confluence_rows", []))
        replay_keys = flatten_keys(payload.get("replay_rows", []))
        missing: dict[str, list[str]] = {}
        for group, required in PATCH_FIELD_GROUPS.items():
            available = replay_keys if group == "replay" else summary_keys
            absent = sorted(k for k in required if k not in available)
            if absent:
                missing[group] = absent
        core_payload = {k: payload.get(k) for k in ("summary", "zone_rows", "oi_flow_rows", "confluence_rows", "replay_rows", "decision_impact_rows", "exit_monitoring_rows") if k in payload}
        dummy_paths = collect_dummy_paths(core_payload) if self.fail_on_dummy_values else []
        filter_status = self._validate_symbol_filter(payload, selected_symbol)
        status = "PASS"
        explanation = ["Patch 1-4 dashboard/report/replay field contract validated"]
        if self.require_all_patch_fields and missing:
            status = "FAIL"
            explanation.append("Required Patch 1-4 fields are missing")
        if dummy_paths:
            status = "FAIL"
            explanation.append("Dummy/fake/placeholder values detected")
        if filter_status != "PASS":
            status = "FAIL"
            explanation.append("Selected-symbol filtering failed")
        return FieldContractValidationResult(status=status, missing_fields=missing, dummy_value_paths=dummy_paths, selected_symbol_filter_status=filter_status, explanation=explanation)

    def _validate_symbol_filter(self, payload: dict[str, Any], selected_symbol: str) -> str:
        symbol = (selected_symbol or "ALL").upper()
        if symbol in {"", "ALL"}:
            return "PASS"
        for area in ("summary", "zone_rows", "oi_flow_rows", "confluence_rows", "replay_rows", "decision_impact_rows", "exit_monitoring_rows"):
            for row in payload.get(area, []) or []:
                if not isinstance(row, dict):
                    continue
                text = " ".join(str(row.get(k, "")) for k in ("symbol", "selected_symbol", "instrument", "underlying", "tradingsymbol")).upper()
                if text and ("NIFTY" in text or "BANKNIFTY" in text) and symbol not in text:
                    return "FAIL"
        return "PASS"
