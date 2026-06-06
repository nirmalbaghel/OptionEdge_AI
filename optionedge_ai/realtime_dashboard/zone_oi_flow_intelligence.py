from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from optionedge_ai.intelligence.zones import SupplyDemandZoneEngine
from optionedge_ai.intelligence.oi_flow import OIFlowStateEngine
from optionedge_ai.intelligence.context import IntradayContextEngine
from optionedge_ai.intelligence.confluence import FlowZoneConfluenceEngine
from optionedge_ai.intelligence.order_flow import OrderFlowConfirmationEngine
from optionedge_ai.intelligence.traps import TrapFakeoutEngine
from optionedge_ai.intelligence.risk_premium import (
    PremiumTrapFusionEngine, ExpiryRiskGovernanceEngine, SpreadValueExitGovernanceEngine,
    OpenTradeAdverseContextEngine, StrategyRiskGovernanceEngine,
)
from optionedge_ai.intelligence.advanced_context import (
    MaxPainContextEngine, VIXRegimeEngine, VolatilityCompressionEngine, AdvancedContextFusionEngine,
)
from optionedge_ai.intelligence.acceptance import (
    ZoneOIFlowAcceptanceAuditor,
    ZoneOIFlowUATReadinessEngine,
    ZoneOIFlowFieldContractValidator,
    ZoneOIFlowNoLookaheadValidator,
    ZoneOIFlowSafetyContractValidator,
)


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


def _first(row: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for k in keys:
        v = row.get(k)
        if v not in (None, "", "None", "null"):
            return v
    return default


def _rec_symbol(row: dict[str, Any]) -> str:
    text = " ".join(str(row.get(k, "")) for k in ("instrument", "symbol", "underlying", "tradingsymbol", "message", "decision_id", "trade_id")).upper()
    if "BANKNIFTY" in text:
        return "BANKNIFTY"
    if "NIFTY" in text:
        return "NIFTY"
    return str(_first(row, "instrument", "symbol", "underlying", default="")).upper()


@dataclass
class ZoneOIFlowDataContract:
    selected_symbol: str
    mode: str
    start: str
    end: str
    summary: list[dict[str, Any]]
    zone_rows: list[dict[str, Any]]
    oi_flow_rows: list[dict[str, Any]]
    confluence_rows: list[dict[str, Any]]
    replay_rows: list[dict[str, Any]]
    decision_impact_rows: list[dict[str, Any]]
    exit_monitoring_rows: list[dict[str, Any]]
    gap_coverage_rows: list[dict[str, Any]]
    data_truth_status: list[dict[str, Any]]
    safety_contract: dict[str, Any]
    acceptance_rows: list[dict[str, Any]] = field(default_factory=list)
    uat_readiness_rows: list[dict[str, Any]] = field(default_factory=list)
    field_contract_rows: list[dict[str, Any]] = field(default_factory=list)
    drilldown_links: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ZoneOIFlowDashboardBuilder:
    """Build dashboard truth rows from already-published candles/OI/decision rows only."""

    def __init__(self) -> None:
        self.zone_engine = SupplyDemandZoneEngine()
        self.oi_engine = OIFlowStateEngine()
        self.context_engine = IntradayContextEngine()
        self.order_flow_engine = OrderFlowConfirmationEngine()
        self.trap_engine = TrapFakeoutEngine()
        self.premium_trap_engine = PremiumTrapFusionEngine()
        self.expiry_risk_engine = ExpiryRiskGovernanceEngine()
        self.spread_exit_engine = SpreadValueExitGovernanceEngine()
        self.adverse_context_engine = OpenTradeAdverseContextEngine()
        self.strategy_risk_engine = StrategyRiskGovernanceEngine()
        self.max_pain_engine = MaxPainContextEngine()
        self.vix_engine = VIXRegimeEngine()
        self.volatility_context_engine = VolatilityCompressionEngine()
        self.advanced_context_engine = AdvancedContextFusionEngine()
        self.acceptance_auditor = ZoneOIFlowAcceptanceAuditor()
        self.uat_readiness_engine = ZoneOIFlowUATReadinessEngine()
        self.field_contract_validator = ZoneOIFlowFieldContractValidator()
        self.no_lookahead_validator = ZoneOIFlowNoLookaheadValidator()
        self.safety_contract_validator = ZoneOIFlowSafetyContractValidator()
        self.confluence = FlowZoneConfluenceEngine()

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        mode: str = "ALL",
        start: str = "",
        end: str = "",
        candle_rows: list[dict[str, Any]] | None = None,
        option_rows: list[dict[str, Any]] | None = None,
        context_rows: list[dict[str, Any]] | None = None,
        decision_rows: list[dict[str, Any]] | None = None,
        exit_rows: list[dict[str, Any]] | None = None,
    ) -> ZoneOIFlowDataContract:
        symbol = (selected_symbol or "ALL").upper()
        candles = self._filter(candle_rows or [], symbol)
        options = self._filter(option_rows or [], symbol)
        context = self._filter(context_rows or [], symbol)
        decisions = self._filter(decision_rows or [], symbol)
        exits = self._filter(exit_rows or [], symbol)
        candles_by_tf = self._candles_by_timeframe(candles)
        spot = self._last_price(candles) or self._last_underlying(options)
        zone = self.zone_engine.analyze(candles_by_tf, symbol=symbol, current_price=spot)
        oi = self.oi_engine.analyze(options, symbol=symbol, spot=spot)
        ctx = self.context_engine.evaluate(context or candles, current_price=spot)
        order_flow = self.order_flow_engine.evaluate(candles, options)
        trap = self.trap_engine.evaluate(candles=candles, intraday=ctx.to_dict(), order_flow=order_flow.to_dict(), oi_flow=oi.to_dict())
        strategy = str(_first(decisions[-1], "strategy", "selected_strategy", "candidate_strategy", default="")) if decisions else ""
        premium_truth = self._premium_truth(options, decisions, exits, spot)
        expiry_truth = dict(premium_truth)
        position_truth = exits[-1] if exits else {}
        strategy_truth = self._strategy_truth(strategy, decisions, exits)
        premium_risk = self.premium_trap_engine.evaluate(premium=premium_truth, zone=zone.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict(), context=ctx.to_dict(), strategy_name=strategy)
        expiry_risk = self.expiry_risk_engine.evaluate(expiry_context=expiry_truth, premium=premium_truth, oi_flow=oi.to_dict(), strategy_name=strategy)
        adverse_context = self.adverse_context_engine.evaluate(position=position_truth, zone=zone.to_dict(), oi_flow=oi.to_dict(), intraday=ctx.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict())
        spread_exit = self.spread_exit_engine.evaluate(position=position_truth, spread_truth=position_truth, adverse_context=adverse_context.to_dict())
        strategy_risk = self.strategy_risk_engine.evaluate(strategy=strategy_truth, capital=strategy_truth, risk_truth=strategy_truth, expiry=expiry_truth)
        advanced_truth = self._advanced_truth(options, context, decisions, exits, premium_truth)
        max_pain_ctx = self.max_pain_engine.evaluate(max_pain_context=advanced_truth, spot=spot)
        vix_ctx = self.vix_engine.evaluate(vix_context=advanced_truth, iv_context={**premium_truth, **advanced_truth})
        vol_ctx = self.volatility_context_engine.evaluate(candles=candles, iv_context={**premium_truth, **advanced_truth}, order_flow=order_flow.to_dict(), trap=trap.to_dict(), premium_risk=premium_risk.to_dict())
        advanced_ctx = self.advanced_context_engine.evaluate(zone_oi=oi.to_dict(), intraday=ctx.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict(), premium_risk=premium_risk.to_dict(), expiry_risk=expiry_risk.to_dict(), strategy_risk=strategy_risk.to_dict(), max_pain=max_pain_ctx.to_dict(), vix=vix_ctx.to_dict(), volatility=vol_ctx.to_dict())
        conf = self.confluence.evaluate(zone_result=zone, oi_flow_result=oi, context_result=ctx, order_flow_result=order_flow, trap_result=trap, premium_risk_result=premium_risk, expiry_risk_result=expiry_risk, exit_governance_result=spread_exit, strategy_risk_result=strategy_risk, advanced_context_result=advanced_ctx, max_pain_result=max_pain_ctx, vix_result=vix_ctx, volatility_result=vol_ctx, strategy_name=strategy)
        zone_rows = zone.zones or ([zone.nearest_demand_zone] if zone.nearest_demand_zone else []) + ([zone.nearest_supply_zone] if zone.nearest_supply_zone else [])
        oi_rows = oi.state_rows or []
        summary = [{
            "selected_symbol": symbol,
            "mode": mode or "ALL",
            "zone_status": zone.status,
            "oi_flow_status": oi.status,
            "nearest_demand_zone": zone.nearest_demand_zone,
            "nearest_supply_zone": zone.nearest_supply_zone,
            "zone_state": zone.zone_state,
            "price_location": zone.price_location,
            "zone_strength": zone.zone_strength,
            "zone_freshness": zone.zone_freshness,
            "retest_count": zone.retest_count,
            "zone_flip_status": zone.zone_flip_status,
            "zone_target": zone.zone_target,
            "zone_invalidation": zone.zone_invalidation,
            "zone_rr": zone.zone_rr,
            "zone_decision_impact": zone.zone_decision_impact,
            "buildup_state": oi.buildup_state,
            "options_flow_state": oi.options_flow_state,
            "call_writing_strength": oi.call_writing_strength,
            "put_writing_strength": oi.put_writing_strength,
            "call_unwinding_status": oi.call_unwinding_status,
            "put_unwinding_status": oi.put_unwinding_status,
            "call_short_covering": oi.call_short_covering,
            "put_short_covering": oi.put_short_covering,
            "oi_wall_shift": oi.oi_wall_shift,
            "covering_only_warning": oi.covering_only_warning,
            "expiry_adjustment_risk": oi.expiry_adjustment_risk,
            "oi_signal_conflict": oi.oi_signal_conflict,
            "oi_data_quality": oi.oi_data_quality,
            "zone_oi_agreement": conf.zone_oi_agreement,
            "trap_risk": conf.trap_risk,
            "entry_quality": conf.entry_quality,
            "target_quality": conf.target_quality,
            "decision_impact": conf.decision_impact,
            "cpr_state": conf.cpr_state,
            "cpr_width_type": conf.cpr_width_type,
            "cpr_breakout_status": conf.cpr_breakout_status,
            "pivot_context": conf.pivot_context,
            "vwap_state": conf.vwap_state,
            "vwap_slope": conf.vwap_slope,
            "opening_range_status": conf.opening_range_status,
            "gap_playbook": conf.gap_playbook,
            "market_profile_state": conf.market_profile_state,
            "poc_vah_val_context": conf.poc_vah_val_context,
            "day_type": conf.day_type,
            "intraday_context_data_quality": conf.intraday_context_data_quality,
            "intraday_context_decision_impact": conf.intraday_context_decision_impact,
            "volume_expansion_status": conf.volume_expansion_status,
            "volume_dryup_status": conf.volume_dryup_status,
            "absorption_status": conf.absorption_status,
            "aggressive_flow_proxy": conf.aggressive_flow_proxy,
            "delta_proxy_divergence": conf.delta_proxy_divergence,
            "volume_climax_status": conf.volume_climax_status,
            "low_volume_breakout_warning": conf.low_volume_breakout_warning,
            "order_flow_proxy_confidence": conf.order_flow_proxy_confidence,
            "order_flow_data_quality": conf.order_flow_data_quality,
            "order_flow_decision_impact": conf.order_flow_decision_impact,
            "trap_type": conf.trap_type,
            "fake_breakout_status": conf.fake_breakout_status,
            "fake_breakdown_status": conf.fake_breakdown_status,
            "stop_hunt_status": conf.stop_hunt_status,
            "failed_orb_status": conf.failed_orb_status,
            "failed_vwap_status": conf.failed_vwap_status,
            "failed_cpr_status": conf.failed_cpr_status,
            "covering_chase_risk": conf.covering_chase_risk,
            "trap_confidence": conf.trap_confidence,
            "trap_decision_impact": conf.trap_decision_impact,
            "trap_explanation": conf.trap_explanation,
            "premium_trap_status": conf.premium_trap_status,
            "premium_expensive_status": conf.premium_expensive_status,
            "theta_decay_risk": conf.theta_decay_risk,
            "iv_crush_risk": conf.iv_crush_risk,
            "liquidity_premium_risk": conf.liquidity_premium_risk,
            "zone_distance_risk": conf.zone_distance_risk,
            "rr_to_next_zone_risk": conf.rr_to_next_zone_risk,
            "premium_decision_impact": conf.premium_decision_impact,
            "premium_trap_explanation": conf.premium_trap_explanation,
            "expiry_risk_status": conf.expiry_risk_status,
            "same_day_expiry_risk": conf.same_day_expiry_risk,
            "near_expiry_theta_gamma_risk": conf.near_expiry_theta_gamma_risk,
            "expiry_adjustment_risk_detail": conf.expiry_adjustment_risk_detail,
            "max_pain_context": conf.max_pain_context,
            "expiry_decision_impact": conf.expiry_decision_impact,
            "expiry_risk_explanation": conf.expiry_risk_explanation,
            "spread_value_health": conf.spread_value_health,
            "spread_collapse_pct": conf.spread_collapse_pct,
            "hard_spread_sl_status": conf.hard_spread_sl_status,
            "stale_price_exit_block": conf.stale_price_exit_block,
            "broker_truth_exit_precedence": conf.broker_truth_exit_precedence,
            "protection_truth_status": conf.protection_truth_status,
            "exit_decision_impact": conf.exit_decision_impact,
            "strategy_risk_governance_status": conf.strategy_risk_governance_status,
            "short_premium_restriction": conf.short_premium_restriction,
            "broker_margin_truth_status": conf.broker_margin_truth_status,
            "max_loss_truth_status": conf.max_loss_truth_status,
            "small_capital_guard_status": conf.small_capital_guard_status,
            "strategy_risk_decision_impact": conf.strategy_risk_decision_impact,
            "strategy_risk_explanation": conf.strategy_risk_explanation,
            "data_quality": "INSUFFICIENT" if zone.data_quality == "INSUFFICIENT" or oi.oi_data_quality == "INSUFFICIENT" else "OK",
            "max_pain_status": conf.max_pain_status,
            "max_pain_value": conf.max_pain_value,
            "distance_from_max_pain": conf.distance_from_max_pain,
            "max_pain_reliability": conf.max_pain_reliability,
            "writer_defense_zone": conf.writer_defense_zone,
            "expiry_magnet_warning": conf.expiry_magnet_warning,
            "max_pain_drift": conf.max_pain_drift,
            "max_pain_decision_impact": conf.max_pain_decision_impact,
            "max_pain_explanation": conf.max_pain_explanation,
            "india_vix_status": conf.india_vix_status,
            "india_vix_value": conf.india_vix_value,
            "vix_regime": conf.vix_regime,
            "vix_spike_status": conf.vix_spike_status,
            "vix_cooldown_status": conf.vix_cooldown_status,
            "vix_source_reliability": conf.vix_source_reliability,
            "iv_vs_vix_divergence": conf.iv_vs_vix_divergence,
            "vix_decision_impact": conf.vix_decision_impact,
            "vix_explanation": conf.vix_explanation,
            "realized_volatility_state": conf.realized_volatility_state,
            "iv_compression_status": conf.iv_compression_status,
            "volatility_compression_score": conf.volatility_compression_score,
            "breakout_readiness": conf.breakout_readiness,
            "volatility_expansion_status": conf.volatility_expansion_status,
            "fake_breakout_volatility_risk": conf.fake_breakout_volatility_risk,
            "volatility_decision_impact": conf.volatility_decision_impact,
            "volatility_explanation": conf.volatility_explanation,
            "advanced_context_status": conf.advanced_context_status,
            "advanced_context_score": conf.advanced_context_score,
            "advanced_context_decision_impact": conf.advanced_context_decision_impact,
            "advanced_context_why_approved": conf.advanced_context_why_approved,
            "advanced_context_why_rejected": conf.advanced_context_why_rejected,
            "advanced_context_why_waiting": conf.advanced_context_why_waiting,
            "advanced_context_data_quality": conf.advanced_context_data_quality,
            "no_fake_data_policy": "ENFORCED",
        }]
        replay_rows = self._build_replay_rows(candles, options, context, decisions, exits, symbol)
        decision_impact_rows = [{
            "symbol": symbol,
            "zone_oi_agreement": conf.zone_oi_agreement,
            "vwap_cpr_pivot_agreement": conf.vwap_cpr_pivot_agreement,
            "trap_risk": conf.trap_risk,
            "final_confidence_impact": conf.final_confidence_impact,
            "why_approved": conf.why_approved,
            "why_rejected": conf.why_rejected,
            "why_waiting": conf.why_waiting,
            "paper_live_common_path": True,
            "intraday_context_decision_impact": conf.intraday_context_decision_impact,
            "order_flow_decision_impact": conf.order_flow_decision_impact,
            "trap_decision_impact": conf.trap_decision_impact,
            "premium_decision_impact": conf.premium_decision_impact,
            "expiry_decision_impact": conf.expiry_decision_impact,
            "exit_decision_impact": conf.exit_decision_impact,
            "strategy_risk_decision_impact": conf.strategy_risk_decision_impact,
            "max_pain_decision_impact": conf.max_pain_decision_impact,
            "vix_decision_impact": conf.vix_decision_impact,
            "volatility_decision_impact": conf.volatility_decision_impact,
            "advanced_context_decision_impact": conf.advanced_context_decision_impact,
        }]
        exit_monitoring = self._exit_monitor_rows(exits, zone, oi, conf)
        data_truth_status = [{"source": "published_dashboard_rows", "status": summary[0]["data_quality"], "missing_candles": not bool(candles), "missing_option_rows": not bool(options)}]
        safety_contract = {
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "historical_fetch": False,
            "decision_recompute_from_dashboard": False,
            "fake_data_generation": False,
            "missing_data_policy": "UNSAFE_OR_INSUFFICIENT_WITH_EXPLANATION",
        }
        acceptance_payload = {
            "summary": summary,
            "zone_rows": zone_rows,
            "oi_flow_rows": oi_rows,
            "confluence_rows": [conf.to_dict()],
            "replay_rows": replay_rows,
            "decision_impact_rows": decision_impact_rows,
            "exit_monitoring_rows": exit_monitoring,
            "gap_coverage_rows": self._gap_coverage_rows(),
            "data_truth_status": data_truth_status,
            "safety_contract": safety_contract,
        }
        field_contract = self.field_contract_validator.validate(acceptance_payload, selected_symbol=symbol)
        no_lookahead = self.no_lookahead_validator.validate(replay_rows)
        safety_validation = self.safety_contract_validator.validate(payload=acceptance_payload)
        uat_readiness = self.uat_readiness_engine.evaluate(acceptance_payload, selected_symbol=symbol)
        acceptance_audit = self.acceptance_auditor.audit(acceptance_payload, selected_symbol=symbol)
        return ZoneOIFlowDataContract(
            selected_symbol=symbol,
            mode=mode or "ALL",
            start=start,
            end=end,
            summary=summary,
            zone_rows=zone_rows,
            oi_flow_rows=oi_rows,
            confluence_rows=[conf.to_dict()],
            replay_rows=replay_rows,
            decision_impact_rows=decision_impact_rows,
            exit_monitoring_rows=exit_monitoring,
            gap_coverage_rows=self._gap_coverage_rows(),
            data_truth_status=data_truth_status,
            safety_contract=safety_contract,
            acceptance_rows=acceptance_audit.coverage_rows,
            uat_readiness_rows=[uat_readiness.to_dict(), no_lookahead.to_dict(), safety_validation.to_dict()],
            field_contract_rows=[field_contract.to_dict()],
            drilldown_links=[
                {"page_id": "optionchainpro", "label": "Open Option Chain Pro"},
                {"page_id": "decisiontruth", "label": "Open Decision Truth"},
                {"page_id": "backtestreplaytrust", "label": "Open Replay Trust"},
                {"page_id": "tradereviewjournal", "label": "Open Trade Review Journal"},
            ],
        )

    def _filter(self, rows: list[dict[str, Any]], symbol: str) -> list[dict[str, Any]]:
        if symbol in {"ALL", ""}:
            return list(rows)
        return [r for r in rows if _rec_symbol(r) in {"", symbol}]

    def _candles_by_timeframe(self, rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
        grouped: dict[str, list[dict[str, Any]]] = {}
        for r in rows:
            tf = str(_first(r, "timeframe", "tf", "interval", default="5m"))
            grouped.setdefault(tf, []).append(r)
        return grouped

    def _last_price(self, rows: list[dict[str, Any]]) -> float:
        for r in reversed(rows):
            p = _sf(_first(r, "close", "ltp", "price", default=0.0))
            if p > 0:
                return p
        return 0.0

    def _last_underlying(self, rows: list[dict[str, Any]]) -> float:
        for r in reversed(rows):
            p = _sf(_first(r, "underlying", "spot", "underlying_price", default=0.0))
            if p > 0:
                return p
        return 0.0

    def _row_time(self, row: dict[str, Any]) -> str:
        return str(_first(row, "timestamp", "time", "candle_time", "source_time", "created_at", default="") or "")

    def _rows_upto_time(self, rows: list[dict[str, Any]], cutoff_time: str) -> list[dict[str, Any]]:
        """Return only rows whose published/source time is not after cutoff_time.

        Rows without a usable timestamp are retained because some dashboard contract
        rows are pre-published static truth rows. Timed rows are strictly bounded by
        candle time, which prevents replay from stamping future state backward.
        """
        if not rows:
            return []
        if not cutoff_time:
            return []
        bounded: list[dict[str, Any]] = []
        for row in rows:
            row_time = self._row_time(row)
            if not row_time or row_time <= cutoff_time:
                bounded.append(row)
        return bounded

    def _replay_state_at(
        self,
        *,
        symbol: str,
        candles: list[dict[str, Any]],
        options: list[dict[str, Any]],
        context: list[dict[str, Any]],
        decisions: list[dict[str, Any]],
        exits: list[dict[str, Any]],
    ) -> tuple[Any, Any, Any, Any, Any, Any]:
        """Recompute Zone/OI/Flow state using only replay-prefix rows.

        This is intentionally separate from the top-level build snapshot. Replay
        rows must be state-safe, not only timestamp-safe; otherwise a final-day
        state could leak into earlier candles even when no_lookahead_source_time
        equals candle_time.
        """
        candles_by_tf = self._candles_by_timeframe(candles)
        spot = self._last_price(candles) or self._last_underlying(options)
        zone = self.zone_engine.analyze(candles_by_tf, symbol=symbol, current_price=spot)
        oi = self.oi_engine.analyze(options, symbol=symbol, spot=spot)
        ctx = self.context_engine.evaluate(context or candles, current_price=spot)
        order_flow = self.order_flow_engine.evaluate(candles, options)
        trap = self.trap_engine.evaluate(candles=candles, intraday=ctx.to_dict(), order_flow=order_flow.to_dict(), oi_flow=oi.to_dict())
        strategy = str(_first(decisions[-1], "strategy", "selected_strategy", "candidate_strategy", default="")) if decisions else ""
        premium_truth = self._premium_truth(options, decisions, exits, spot)
        expiry_truth = dict(premium_truth)
        position_truth = exits[-1] if exits else {}
        strategy_truth = self._strategy_truth(strategy, decisions, exits)
        premium_risk = self.premium_trap_engine.evaluate(premium=premium_truth, zone=zone.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict(), context=ctx.to_dict(), strategy_name=strategy)
        expiry_risk = self.expiry_risk_engine.evaluate(expiry_context=expiry_truth, premium=premium_truth, oi_flow=oi.to_dict(), strategy_name=strategy)
        adverse_context = self.adverse_context_engine.evaluate(position=position_truth, zone=zone.to_dict(), oi_flow=oi.to_dict(), intraday=ctx.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict())
        spread_exit = self.spread_exit_engine.evaluate(position=position_truth, spread_truth=position_truth, adverse_context=adverse_context.to_dict())
        strategy_risk = self.strategy_risk_engine.evaluate(strategy=strategy_truth, capital=strategy_truth, risk_truth=strategy_truth, expiry=expiry_truth)
        advanced_truth = self._advanced_truth(options, context, decisions, exits, premium_truth)
        max_pain_ctx = self.max_pain_engine.evaluate(max_pain_context=advanced_truth, spot=spot)
        vix_ctx = self.vix_engine.evaluate(vix_context=advanced_truth, iv_context={**premium_truth, **advanced_truth})
        vol_ctx = self.volatility_context_engine.evaluate(candles=candles, iv_context={**premium_truth, **advanced_truth}, order_flow=order_flow.to_dict(), trap=trap.to_dict(), premium_risk=premium_risk.to_dict())
        advanced_ctx = self.advanced_context_engine.evaluate(zone_oi=oi.to_dict(), intraday=ctx.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict(), premium_risk=premium_risk.to_dict(), expiry_risk=expiry_risk.to_dict(), strategy_risk=strategy_risk.to_dict(), max_pain=max_pain_ctx.to_dict(), vix=vix_ctx.to_dict(), volatility=vol_ctx.to_dict())
        conf = self.confluence.evaluate(zone_result=zone, oi_flow_result=oi, context_result=ctx, order_flow_result=order_flow, trap_result=trap, premium_risk_result=premium_risk, expiry_risk_result=expiry_risk, exit_governance_result=spread_exit, strategy_risk_result=strategy_risk, advanced_context_result=advanced_ctx, max_pain_result=max_pain_ctx, vix_result=vix_ctx, volatility_result=vol_ctx, strategy_name=strategy)
        return zone, oi, conf, ctx, order_flow, trap

    def _build_replay_rows(self, candles: list[dict[str, Any]], options: list[dict[str, Any]], context: list[dict[str, Any]], decisions: list[dict[str, Any]], exits: list[dict[str, Any]], symbol: str) -> list[dict[str, Any]]:
        out = []
        replay_candles = candles[-80:]
        for idx, c in enumerate(replay_candles):
            candle_time = self._row_time(c)
            absolute_idx = len(candles) - len(replay_candles) + idx
            candle_prefix = candles[: absolute_idx + 1]
            option_prefix = self._rows_upto_time(options, candle_time)
            context_prefix = self._rows_upto_time(context, candle_time)
            decision_prefix = self._rows_upto_time(decisions, candle_time)
            exit_prefix = self._rows_upto_time(exits, candle_time)
            zone, oi, conf, ctx, order_flow, trap = self._replay_state_at(
                symbol=symbol,
                candles=candle_prefix,
                options=option_prefix,
                context=context_prefix,
                decisions=decision_prefix,
                exits=exit_prefix,
            )
            out.append({
                "candle_time": candle_time,
                "zone_state_at_candle": zone.zone_state,
                "oi_state_at_candle": oi.buildup_state,
                "options_flow_at_candle": oi.options_flow_state,
                "decision_impact_at_candle": conf.decision_impact,
                "intraday_context_at_candle": getattr(ctx, "intraday_context_decision_impact", "NEUTRAL"),
                "volume_order_flow_at_candle": getattr(order_flow, "order_flow_decision_impact", "NEUTRAL"),
                "trap_state_at_candle": getattr(trap, "trap_type", "UNKNOWN"),
                "premium_trap_at_candle": getattr(conf, "premium_trap_status", "UNKNOWN"),
                "expiry_risk_at_candle": getattr(conf, "expiry_risk_status", "UNKNOWN"),
                "spread_value_exit_state_at_candle": getattr(conf, "spread_value_health", "UNKNOWN"),
                "strategy_risk_state_at_candle": getattr(conf, "strategy_risk_governance_status", "UNKNOWN"),
                "max_pain_context_at_candle": getattr(conf, "max_pain_status", "UNPUBLISHED"),
                "vix_regime_at_candle": getattr(conf, "vix_regime", "INSUFFICIENT_DATA"),
                "volatility_state_at_candle": getattr(conf, "realized_volatility_state", "INSUFFICIENT_DATA"),
                "advanced_context_at_candle": getattr(conf, "advanced_context_status", "INSUFFICIENT_DATA"),
                "no_lookahead_source_time": candle_time,
                "replay_candle_prefix_rows": len(candle_prefix),
                "replay_option_prefix_rows": len(option_prefix),
                "replay_context_prefix_rows": len(context_prefix),
                "missed_trade_reason": "INSUFFICIENT_DATA" if zone.status == "INSUFFICIENT_DATA" or oi.status == "INSUFFICIENT_DATA" or getattr(ctx, "status", "") == "INSUFFICIENT_DATA" else "",
                "bad_trade_reason": "TRAP_RISK" if conf.trap_risk == "HIGH" or getattr(trap, "trap_decision_impact", "") == "BLOCK" else "",
            })
        return out

    def _exit_monitor_rows(self, exits: list[dict[str, Any]], zone: Any, oi: Any, conf: Any) -> list[dict[str, Any]]:
        base = []
        if exits:
            for r in exits[-80:]:
                base.append({
                    "trade_id": r.get("trade_id"),
                    "spread_value_health": _first(r, "spread_value_health", "classification", default="UNKNOWN"),
                    "premium_collapse_warning": _first(r, "premium_collapse_warning", "spread_collapse", default=""),
                    "reached_supply_with_call_writing": zone.price_location == "AT_SUPPLY" and oi.call_writing_strength >= 50,
                    "reached_demand_with_put_writing": zone.price_location == "AT_DEMAND" and oi.put_writing_strength >= 50,
                    "oi_flip_against_trade": oi.oi_signal_conflict == "CONFLICT",
                    "protection_verified": _first(r, "protection_verified", "protection_status", default="UNKNOWN"),
                    "fill_verified": _first(r, "fill_verified", default="UNKNOWN"),
                    "exit_escalation_reason": conf.exit_escalation_reason,
                    "failed_breakout_context": getattr(conf, "fake_breakout_status", "UNKNOWN"),
                    "volume_climax_status": getattr(conf, "volume_climax_status", "UNKNOWN"),
                    "intraday_exit_context": getattr(conf, "intraday_context_decision_impact", "NEUTRAL"),
                    "spread_collapse_pct": getattr(conf, "spread_collapse_pct", 0.0),
                    "hard_spread_sl_status": getattr(conf, "hard_spread_sl_status", "UNKNOWN"),
                    "stale_price_exit_block": getattr(conf, "stale_price_exit_block", "UNKNOWN"),
                    "broker_truth_exit_precedence": getattr(conf, "broker_truth_exit_precedence", "ENFORCED"),
                    "exit_decision_impact": getattr(conf, "exit_decision_impact", "NEUTRAL"),
                })
        else:
            base.append({"status": "NO_OPEN_EXIT_ROWS", "exit_escalation_reason": conf.exit_escalation_reason or "No published open trade exit row"})
        return base


    def _premium_truth(self, options: list[dict[str, Any]], decisions: list[dict[str, Any]], exits: list[dict[str, Any]], spot: float) -> dict[str, Any]:
        out: dict[str, Any] = {"spot": spot}
        for src in ((decisions[-1] if decisions else {}), (options[-1] if options else {}), (exits[-1] if exits else {})):
            for key in ("premium", "selected_premium", "entry_premium", "net_debit", "spread_debit", "current_premium", "expected_move", "movement_potential", "bid_ask_spread_pct", "spread_pct", "liquidity_score", "theta_decay_score", "premium_decay_risk", "iv_crush_score", "iv_rank", "iv_percentile", "iv_crush_risk", "expiry", "selected_expiry", "days_to_expiry", "hours_to_expiry", "max_pain", "max_pain_level"):
                if key in src and src[key] not in (None, ""):
                    out[key] = src[key]
        return out

    def _advanced_truth(self, options: list[dict[str, Any]], context: list[dict[str, Any]], decisions: list[dict[str, Any]], exits: list[dict[str, Any]], premium_truth: dict[str, Any]) -> dict[str, Any]:
        out: dict[str, Any] = dict(premium_truth or {})
        keys = ("max_pain", "max_pain_value", "max_pain_level", "published_max_pain", "max_pain_status", "max_pain_reliability", "previous_max_pain", "max_pain_drift", "india_vix", "india_vix_value", "vix", "vix_value", "india_vix_status", "vix_status", "vix_source_reliability", "previous_vix", "previous_india_vix", "vix_change_pct", "atm_iv", "iv", "implied_volatility", "average_iv", "iv_percentile", "iv_rank", "iv_change_pct")
        for src in ((options[-1] if options else {}), (context[-1] if context else {}), (decisions[-1] if decisions else {}), (exits[-1] if exits else {})):
            for key in keys:
                if key in src and src[key] not in (None, ""):
                    out[key] = src[key]
        return out

    def _strategy_truth(self, strategy: str, decisions: list[dict[str, Any]], exits: list[dict[str, Any]]) -> dict[str, Any]:
        out: dict[str, Any] = {"strategy": strategy}
        for src in ((decisions[-1] if decisions else {}), (exits[-1] if exits else {})):
            for key in ("max_loss", "worst_case_loss", "defined_max_loss", "broker_margin", "required_margin", "margin_required", "broker_margin_truth_status", "margin_status", "max_loss_truth_status", "small_capital_mode", "is_small_capital", "available_capital", "capital", "event_day", "event_risk"):
                if key in src and src[key] not in (None, ""):
                    out[key] = src[key]
        return out

    def _gap_coverage_rows(self) -> list[dict[str, Any]]:
        return [
            {"bucket": "P0 Supply/Demand Zones", "status": "IMPLEMENTED_STRONG", "coverage": "dynamic zones, freshness, retest, flip, invalidation, RR, no-lookahead source time"},
            {"bucket": "P0 OI Build-up/Options Flow", "status": "IMPLEMENTED_STRONG", "coverage": "long/short buildup, short covering, long unwinding, call/put writing/unwinding/short covering"},
            {"bucket": "P1 Intraday Context", "status": "IMPLEMENTED_STRONG_FOR_PATCH_2", "coverage": "CPR width/breakout, pivots, VWAP reclaim/rejection, ORB/gap playbook, POC/VAH/VAL, day type"},
            {"bucket": "P1 Volume/Order-flow", "status": "IMPLEMENTED_STRONG_WITH_PROXY_LIMITATION", "coverage": "relative volume, dry-up, absorption proxy, aggressive flow proxy, delta proxy divergence, climax, low-volume breakout warning"},
            {"bucket": "P1 Trap/Fakeout", "status": "IMPLEMENTED_STRONG_FOR_PATCH_2", "coverage": "fake breakout/breakdown, stop-hunt, failed OR/VWAP/CPR, covering-only chase risk"},
            {"bucket": "P1 Risk/Premium/Expiry", "status": "IMPLEMENTED_STRONG_FOR_PATCH_3", "coverage": "premium trap fusion, expiry governance, spread-value exit governance and strategy risk handoff"},
            {"bucket": "P2 Volatility/VIX/Max Pain/Advanced Context", "status": "IMPLEMENTED_STRONG_FOR_PATCH_4", "coverage": "published max-pain context, India VIX regime, volatility compression/expansion and advanced context fusion"},
        ]


def build_zone_oi_flow_intelligence(**kwargs: Any) -> dict[str, Any]:
    return ZoneOIFlowDashboardBuilder().build(**kwargs).to_dict()
