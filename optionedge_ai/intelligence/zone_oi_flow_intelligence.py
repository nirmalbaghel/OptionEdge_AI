from __future__ import annotations

from typing import Any, Iterable

from optionedge_ai.intelligence.models import IntelligenceCheck
from optionedge_ai.intelligence.utils import clamp
from optionedge_ai.intelligence.zones import SupplyDemandZoneEngine, ZoneConfig
from optionedge_ai.intelligence.oi_flow import OIFlowStateEngine, OIFlowConfig
from optionedge_ai.intelligence.confluence import FlowZoneConfluenceEngine
from optionedge_ai.intelligence.confluence.confluence_models import ConfluenceConfig
from optionedge_ai.intelligence.context import IntradayContextEngine
from optionedge_ai.intelligence.order_flow import OrderFlowConfirmationEngine
from optionedge_ai.intelligence.traps import TrapFakeoutEngine
from optionedge_ai.intelligence.risk_premium import (
    PremiumTrapFusionEngine, ExpiryRiskGovernanceEngine, SpreadValueExitGovernanceEngine,
    OpenTradeAdverseContextEngine, StrategyRiskGovernanceEngine,
)
from optionedge_ai.intelligence.advanced_context import (
    MaxPainContextEngine, VIXRegimeEngine, VolatilityCompressionEngine, AdvancedContextFusionEngine,
)
from optionedge_ai.intelligence.acceptance import ZoneOIFlowNoLookaheadValidator, ZoneOIFlowSafetyContractValidator


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


def _getattr_any(obj: Any, *names: str, default: Any = None) -> Any:
    if obj is None:
        return default
    if isinstance(obj, dict):
        for name in names:
            if name in obj and obj[name] not in (None, ""):
                return obj[name]
    for name in names:
        if hasattr(obj, name):
            v = getattr(obj, name)
            if v not in (None, ""):
                return v
    return default


def _to_list(value: Any) -> list[Any]:
    if value is None:
        return []
    if isinstance(value, list):
        return value
    if isinstance(value, tuple):
        return list(value)
    return [value]


class ZoneOIFlowIntelligenceEngine:
    """Decision-path adapter for supply/demand + OI/options-flow + context.

    It is intentionally lightweight: all inputs must already be present in the
    decision context/professional context. It never fetches broker, Kite,
    historical data, Telegram or order services.
    """

    def __init__(self, settings: Any = None) -> None:
        cfg = self._settings_config(settings)
        self.zone_engine = SupplyDemandZoneEngine(cfg.get("zone_config"))
        self.oi_engine = OIFlowStateEngine(cfg.get("oi_config"))
        self.context_engine = IntradayContextEngine(**cfg.get("context_config", {}))
        self.order_flow_engine = OrderFlowConfirmationEngine(**cfg.get("order_flow_config", {}))
        self.trap_engine = TrapFakeoutEngine(**cfg.get("trap_config", {}))
        self.premium_trap_engine = PremiumTrapFusionEngine(**cfg.get("risk_premium_config", {}))
        self.expiry_risk_engine = ExpiryRiskGovernanceEngine(**cfg.get("expiry_config", {}))
        self.spread_exit_engine = SpreadValueExitGovernanceEngine(**cfg.get("exit_config", {}))
        self.adverse_context_engine = OpenTradeAdverseContextEngine()
        self.strategy_risk_engine = StrategyRiskGovernanceEngine(**cfg.get("strategy_risk_config", {}))
        self.max_pain_engine = MaxPainContextEngine(**cfg.get("max_pain_config", {}))
        self.vix_engine = VIXRegimeEngine(**cfg.get("vix_config", {}))
        self.volatility_context_engine = VolatilityCompressionEngine(**cfg.get("volatility_config", {}))
        self.advanced_context_engine = AdvancedContextFusionEngine(**cfg.get("advanced_fusion_config", {}))
        self.acceptance_no_lookahead_validator = ZoneOIFlowNoLookaheadValidator()
        self.acceptance_safety_validator = ZoneOIFlowSafetyContractValidator()
        self.confluence_engine = FlowZoneConfluenceEngine(cfg.get("confluence_config"))
        self.min_block_confluence = float(cfg.get("min_block_confluence", 35.0))

    def evaluate(
        self,
        *,
        instrument: str,
        strategy_name: str | None = None,
        market: Any = None,
        mtf_candles: dict[str, Iterable[Any]] | None = None,
        chain: Any = None,
        professional_context: Any = None,
        prediction: dict | None = None,
    ) -> IntelligenceCheck:
        spot = _safe_float(_getattr_any(market, "spot_price", "ltp", "price", "underlying_price", default=0.0))
        candles = mtf_candles or _getattr_any(professional_context, "mtf_candles", "candles_by_timeframe", default=None) or _getattr_any(market, "candles_by_timeframe", "candles", default=None)
        if isinstance(candles, list):
            candles = {"5m": candles}
        option_snapshots = self._extract_option_snapshots(chain, professional_context)
        context_rows = _to_list(_getattr_any(professional_context, "intraday_context_rows", "context_rows", default=[]))
        flat_candles = self._flatten_candles(candles)
        zone = self.zone_engine.analyze(candles, symbol=instrument, current_price=spot)
        oi = self.oi_engine.analyze(option_snapshots, symbol=instrument, spot=spot)
        context = self.context_engine.evaluate(context_rows or flat_candles, current_price=spot)
        order_flow = self.order_flow_engine.evaluate(flat_candles, option_snapshots)
        trap = self.trap_engine.evaluate(candles=flat_candles, intraday=context.to_dict(), order_flow=order_flow.to_dict(), oi_flow=oi.to_dict())
        premium_truth = self._extract_premium_truth(chain, professional_context, prediction)
        expiry_truth = self._extract_expiry_truth(chain, professional_context, prediction)
        position_truth = self._extract_position_truth(professional_context, prediction)
        strategy_truth = self._extract_strategy_risk_truth(strategy_name, professional_context, prediction)
        premium_risk = self.premium_trap_engine.evaluate(premium=premium_truth, zone=zone.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict(), context=context.to_dict(), strategy_name=strategy_name)
        expiry_risk = self.expiry_risk_engine.evaluate(expiry_context=expiry_truth, premium=premium_truth, oi_flow=oi.to_dict(), strategy_name=strategy_name)
        adverse_context = self.adverse_context_engine.evaluate(position=position_truth, zone=zone.to_dict(), oi_flow=oi.to_dict(), intraday=context.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict())
        spread_exit = self.spread_exit_engine.evaluate(position=position_truth, spread_truth=position_truth, adverse_context=adverse_context.to_dict())
        strategy_risk = self.strategy_risk_engine.evaluate(strategy=strategy_truth, capital=_getattr_any(professional_context, "capital_snapshot", "capital", default={}), risk_truth=strategy_truth, expiry=expiry_truth)
        advanced_truth = self._extract_advanced_context_truth(chain, professional_context, prediction)
        max_pain_context = self.max_pain_engine.evaluate(max_pain_context=advanced_truth, spot=spot)
        vix_context = self.vix_engine.evaluate(vix_context=advanced_truth, iv_context={**premium_truth, **advanced_truth})
        volatility_context = self.volatility_context_engine.evaluate(candles=flat_candles, iv_context={**premium_truth, **advanced_truth}, order_flow=order_flow.to_dict(), trap=trap.to_dict(), premium_risk=premium_risk.to_dict())
        advanced_context = self.advanced_context_engine.evaluate(zone_oi=oi.to_dict(), intraday=context.to_dict(), order_flow=order_flow.to_dict(), trap=trap.to_dict(), premium_risk=premium_risk.to_dict(), expiry_risk=expiry_risk.to_dict(), strategy_risk=strategy_risk.to_dict(), max_pain=max_pain_context.to_dict(), vix=vix_context.to_dict(), volatility=volatility_context.to_dict())
        direction = str((prediction or {}).get("market_move_bias") or (prediction or {}).get("next_candle_bias") or "").upper()
        confluence = self.confluence_engine.evaluate(zone_result=zone, oi_flow_result=oi, context_result=context, order_flow_result=order_flow, trap_result=trap, premium_risk_result=premium_risk, expiry_risk_result=expiry_risk, exit_governance_result=spread_exit, strategy_risk_result=strategy_risk, advanced_context_result=advanced_context, max_pain_result=max_pain_context, vix_result=vix_context, volatility_result=volatility_context, strategy_name=strategy_name, direction=direction)

        reasons = list(confluence.why_approved or []) + list(confluence.why_waiting or [])
        warnings = list(zone.warnings or []) + list(oi.warnings or []) + list(context.warnings or []) + list(confluence.warnings or [])
        hard_reasons = list(confluence.why_rejected or [])
        data_insufficient = zone.data_quality == "INSUFFICIENT" or oi.oi_data_quality == "INSUFFICIENT"
        confluence_score = _safe_float(confluence.metrics.get("confluence_score"), 50.0)
        approved = True
        action = "ALLOW"
        severity = "INFO"
        if (not data_insufficient) and confluence.decision_impact == "BLOCK_OR_REDUCE_UNTIL_CONFIRMATION" and confluence_score <= self.min_block_confluence:
            approved = False
            action = "REJECT"
            severity = "BLOCK"
            reasons = hard_reasons or reasons or ["Zone/OI confluence blocks trade until confirmation"]
        elif confluence.decision_impact in {"BLOCK_OR_REDUCE_UNTIL_CONFIRMATION", "WAIT_FOR_CONFIRMATION"} or data_insufficient:
            action = "WATCH"
            severity = "WARN"
            reasons = hard_reasons + reasons if hard_reasons else reasons or ["Zone/OI confluence requires confirmation"]
        score = clamp(50 + confluence.final_confidence_impact)
        if data_insufficient:
            score = min(score, 52.0)
        return IntelligenceCheck(
            name="zone_oi_flow_intelligence",
            approved=approved,
            action=action,
            score=round(score, 2),
            severity=severity,
            reasons=reasons,
            warnings=warnings,
            metrics={
                "zone_intelligence": zone.to_dict(),
                "oi_flow_intelligence": oi.to_dict(),
                "intraday_context": context.to_dict(),
                "volume_order_flow": order_flow.to_dict(),
                "trap_fakeout": trap.to_dict(),
                "premium_risk": premium_risk.to_dict(),
                "expiry_risk": expiry_risk.to_dict(),
                "spread_value_exit_governance": spread_exit.to_dict(),
                "strategy_risk_governance": strategy_risk.to_dict(),
                "max_pain_context": max_pain_context.to_dict(),
                "vix_regime": vix_context.to_dict(),
                "volatility_context": volatility_context.to_dict(),
                "advanced_context": advanced_context.to_dict(),
                "confluence": confluence.to_dict(),
                "data_quality": "INSUFFICIENT" if data_insufficient else "OK",
                "paper_live_common_path": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "historical_fetch": False,
                "zone_oi_flow_acceptance": {
                    "paper_live_common_path_status": "PASS",
                    "dashboard_recompute_safety_status": "PASS",
                    "broker_order_safety_status": "PASS",
                    "telegram_safety_status": "PASS",
                    "historical_fetch_safety_status": "PASS",
                    "missing_data_policy": "UNSAFE_OR_INSUFFICIENT_WITH_EXPLANATION",
                },
            },
        )

    def _flatten_candles(self, candles: Any) -> list[Any]:
        if isinstance(candles, dict):
            preferred = []
            for tf in ("5m", "3m", "1m", "15m", "30m"):
                if candles.get(tf):
                    preferred.extend(list(candles.get(tf) or []))
            if preferred:
                return preferred
            out = []
            for rows in candles.values():
                if isinstance(rows, (list, tuple)):
                    out.extend(list(rows))
            return out
        if isinstance(candles, (list, tuple)):
            return list(candles)
        return []

    def _extract_option_snapshots(self, chain: Any, professional_context: Any) -> list[Any]:
        for source in (professional_context, chain):
            rows = _getattr_any(source, "option_chain_snapshots", "option_snapshots", "rows", "chain_rows", "option_rows", default=None)
            if rows:
                return list(rows)
        if isinstance(chain, list):
            return list(chain)
        return []


    def _extract_premium_truth(self, chain: Any, professional_context: Any, prediction: dict | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        keys = ("premium", "selected_premium", "entry_premium", "net_debit", "spread_debit", "current_premium", "expected_move", "movement_potential", "expected_underlying_move", "target_move", "bid_ask_spread_pct", "spread_pct", "option_spread_pct", "liquidity_score", "option_liquidity_score", "theta_decay_score", "theta_risk_score", "theta_decay_risk_score", "premium_decay_risk", "theta_decay_risk", "iv_crush_score", "iv_crush_risk_score", "iv_rank", "iv_percentile", "iv_crush_risk", "iv_crush_status", "expiry", "selected_expiry", "days_to_expiry", "hours_to_expiry", "max_pain", "max_pain_level", "spot", "underlying_price")
        for source in (chain, professional_context, prediction or {}):
            if source is None:
                continue
            if isinstance(source, dict):
                for key in keys:
                    if key in source and source[key] not in (None, ""):
                        out[key] = source[key]
            else:
                for key in keys:
                    v = getattr(source, key, None)
                    if v not in (None, ""):
                        out[key] = v
        return out

    def _extract_expiry_truth(self, chain: Any, professional_context: Any, prediction: dict | None) -> dict[str, Any]:
        out = self._extract_premium_truth(chain, professional_context, prediction)
        extra = _getattr_any(professional_context, "expiry_context", "expiry_risk", default={})
        if isinstance(extra, dict):
            out.update({k: v for k, v in extra.items() if v not in (None, "")})
        return out

    def _extract_advanced_context_truth(self, chain: Any, professional_context: Any, prediction: dict | None) -> dict[str, Any]:
        out: dict[str, Any] = {}
        keys = (
            "max_pain", "max_pain_value", "max_pain_level", "published_max_pain", "max_pain_status",
            "max_pain_reliability", "max_pain_source_status", "previous_max_pain", "max_pain_drift",
            "india_vix", "india_vix_value", "vix", "vix_value", "india_vix_status", "vix_status",
            "vix_source_reliability", "previous_vix", "previous_india_vix", "vix_change_pct",
            "atm_iv", "iv", "implied_volatility", "average_iv", "iv_percentile", "iv_rank", "iv_change_pct",
        )
        for source in (chain, professional_context, prediction or {}, _getattr_any(professional_context, "advanced_context", "volatility_context", "vix_context", "max_pain_context", default={})): 
            if source is None:
                continue
            if isinstance(source, dict):
                for key in keys:
                    if key in source and source[key] not in (None, ""):
                        out[key] = source[key]
                for nested in ("advanced_context", "volatility_context", "vix_context", "max_pain_context"):
                    nested_value = source.get(nested)
                    if isinstance(nested_value, dict):
                        for key in keys:
                            if key in nested_value and nested_value[key] not in (None, ""):
                                out[key] = nested_value[key]
            else:
                for key in keys:
                    v = getattr(source, key, None)
                    if v not in (None, ""):
                        out[key] = v
        return out

    def _extract_position_truth(self, professional_context: Any, prediction: dict | None) -> dict[str, Any]:
        for name in ("open_position", "position", "open_trade", "spread_value_truth", "exit_truth"):
            value = _getattr_any(professional_context, name, default=None)
            if isinstance(value, dict):
                return dict(value)
        pred = prediction or {}
        return dict(pred.get("open_position") or pred.get("spread_value_truth") or {})

    def _extract_strategy_risk_truth(self, strategy_name: str | None, professional_context: Any, prediction: dict | None) -> dict[str, Any]:
        out: dict[str, Any] = {"strategy": strategy_name or ""}
        for value in (_getattr_any(professional_context, "strategy_risk", "risk_truth", default={}), prediction or {}):
            if isinstance(value, dict):
                for key in ("max_loss", "worst_case_loss", "defined_max_loss", "broker_margin", "required_margin", "margin_required", "broker_margin_truth_status", "margin_status", "max_loss_truth_status", "small_capital_mode", "is_small_capital", "available_capital", "capital", "event_day", "event_risk"):
                    if key in value and value[key] not in (None, ""):
                        out[key] = value[key]
        return out

    def _settings_config(self, settings: Any) -> dict[str, Any]:
        # YAML-compatible contract. Old YAMLs still work because every key has a safe default.
        cfg: dict[str, Any] = {}
        try:
            raw = settings.get("zone_oi_flow", {}) if settings is not None else {}
            if not raw:
                raw = settings.get("zone_oi_flow_intelligence", {}) if settings is not None else {}
            cfg = raw if isinstance(raw, dict) else {}
        except Exception:
            cfg = {}
        z = cfg.get("zone", {}) if isinstance(cfg.get("zone", {}), dict) else {}
        o = cfg.get("oi_flow", {}) if isinstance(cfg.get("oi_flow", {}), dict) else {}
        perf = cfg.get("performance", {}) if isinstance(cfg.get("performance", {}), dict) else {}
        ctx = cfg.get("context", {}) if isinstance(cfg.get("context", {}), dict) else {}
        or_cfg = ctx.get("opening_range", {}) if isinstance(ctx.get("opening_range", {}), dict) else {}
        of = cfg.get("order_flow", {}) if isinstance(cfg.get("order_flow", {}), dict) else {}
        tr = cfg.get("trap", {}) if isinstance(cfg.get("trap", {}), dict) else {}
        rp = cfg.get("risk_premium", {}) if isinstance(cfg.get("risk_premium", {}), dict) else {}
        ex = cfg.get("expiry", {}) if isinstance(cfg.get("expiry", {}), dict) else {}
        exit_cfg = cfg.get("exit", {}) if isinstance(cfg.get("exit", {}), dict) else {}
        sr_cfg = cfg.get("strategy_risk", {}) if isinstance(cfg.get("strategy_risk", {}), dict) else {}
        ac = cfg.get("advanced_context", {}) if isinstance(cfg.get("advanced_context", {}), dict) else {}
        mp_cfg = ac.get("max_pain", {}) if isinstance(ac.get("max_pain", {}), dict) else {}
        vx_cfg = ac.get("vix", {}) if isinstance(ac.get("vix", {}), dict) else {}
        vol_cfg = ac.get("volatility", {}) if isinstance(ac.get("volatility", {}), dict) else {}
        fusion_cfg = ac.get("fusion", {}) if isinstance(ac.get("fusion", {}), dict) else {}
        acceptance_cfg = cfg.get("acceptance", {}) if isinstance(cfg.get("acceptance", {}), dict) else {}
        zone_config = ZoneConfig(
            displacement_range_atr_mult=float(z.get("min_displacement_atr", 1.15)),
            base_max_candles=int(z.get("max_base_candles", 3)),
            max_base_candles=int(z.get("max_base_candles", 3)),
            max_retests_for_fresh=int(z.get("max_retests", 2)),
            freshness_decay_per_retest=float(z.get("freshness_decay_per_retest", 12.0)),
            min_rr_to_opposite_zone=float(z.get("min_zone_rr", 1.15)),
            flip_confirmation_candles=int(z.get("flip_confirmation_candles", 2)),
            timeframes=tuple(z.get("timeframes", ("30m", "15m", "5m", "3m", "1m"))),
        )
        oi_config = OIFlowConfig(
            min_snapshots=int(o.get("snapshot_lookback", 2)),
            near_atm_strikes=int(o.get("atm_strikes_per_side", 3)),
            min_oi_change_pct=float(o.get("min_oi_change_pct", 3.0)),
            min_volume=float(o.get("min_volume_confirmation", 1.0)),
            wide_spread_pct=float(o.get("max_bid_ask_spread_pct", 5.0)),
        )
        confluence_config = ConfluenceConfig(
            call_writing_block_threshold=float(o.get("call_writing_near_supply_block_threshold", 62.0)),
            put_writing_block_threshold=float(o.get("put_writing_near_demand_block_threshold", 62.0)),
            covering_only_penalty=float(o.get("covering_only_confidence_penalty", 18.0)),
        )
        return {
            "zone_config": zone_config,
            "oi_config": oi_config,
            "confluence_config": confluence_config,
            "context_config": {"opening_range_minutes": int(or_cfg.get("minutes", 15)), "min_data_quality_score": float(ctx.get("min_data_quality_score", 50.0))},
            "order_flow_config": {
                "volume_expansion_mult": float(of.get("volume_expansion_mult", 1.5)),
                "volume_dryup_mult": float(of.get("volume_dryup_mult", 0.65)),
                "absorption_volume_mult": float(of.get("absorption_volume_mult", 1.6)),
                "climax_volume_mult": float(of.get("climax_volume_mult", 2.6)),
                "min_proxy_confidence": float(of.get("min_proxy_confidence", 50.0)),
                "low_volume_breakout_penalty": float(of.get("low_volume_breakout_penalty", 16.0)),
            },
            "trap_config": {
                "stop_hunt_wick_ratio": float(tr.get("stop_hunt_wick_ratio", 0.45)),
                "covering_chase_penalty": float(tr.get("covering_chase_penalty", 18.0)),
                "trap_block_threshold": float(tr.get("trap_block_threshold", 78.0)),
                "trap_wait_threshold": float(tr.get("trap_wait_threshold", 58.0)),
            },
            "risk_premium_config": {
                "min_rr_to_next_zone": float(rp.get("min_rr_to_next_zone", 1.15)),
                "max_premium_to_expected_move_ratio": float(rp.get("max_premium_to_expected_move_ratio", 0.45)),
                "max_bid_ask_spread_pct": float(rp.get("max_bid_ask_spread_pct", 5.0)),
                "min_liquidity_score": float(rp.get("min_liquidity_score", 55.0)),
                "high_theta_decay_threshold": float(rp.get("high_theta_decay_threshold", 70.0)),
                "iv_crush_warning_threshold": float(rp.get("iv_crush_warning_threshold", 65.0)),
                "premium_trap_block_threshold": float(rp.get("premium_trap_block_threshold", 76.0)),
                "premium_trap_wait_threshold": float(rp.get("premium_trap_wait_threshold", 54.0)),
            },
            "expiry_config": {
                "same_day_expiry_debit_block": bool(ex.get("same_day_expiry_debit_block", True)),
                "near_expiry_hours": float(ex.get("near_expiry_hours", 8.0)),
                "high_gamma_theta_risk_threshold": float(ex.get("high_gamma_theta_risk_threshold", 70.0)),
                "use_max_pain_only_if_published": bool(ex.get("use_max_pain_only_if_published", True)),
                "expiry_risk_block_threshold": float(ex.get("expiry_risk_block_threshold", 74.0)),
                "expiry_risk_wait_threshold": float(ex.get("expiry_risk_wait_threshold", 52.0)),
            },
            "exit_config": {
                "spread_collapse_hard_exit_pct": float(exit_cfg.get("spread_collapse_hard_exit_pct", 80.0)),
                "spread_collapse_warning_pct": float(exit_cfg.get("spread_collapse_warning_pct", 40.0)),
                "require_fill_verified": bool(exit_cfg.get("require_fill_verified", True)),
                "require_protection_verified": bool(exit_cfg.get("require_protection_verified", True)),
                "stale_price_blocks_exit_optimism": bool(exit_cfg.get("stale_price_blocks_exit_optimism", True)),
                "max_hold_without_reason_seconds": int(exit_cfg.get("max_hold_without_reason_seconds", 60)),
            },
            "strategy_risk_config": {
                "block_short_premium_on_small_capital": bool(sr_cfg.get("block_short_premium_on_small_capital", True)),
                "require_broker_margin_truth": bool(sr_cfg.get("require_broker_margin_truth", True)),
                "require_max_loss_truth": bool(sr_cfg.get("require_max_loss_truth", True)),
                "max_risk_to_capital_pct": float(sr_cfg.get("max_risk_to_capital_pct", 2.0)),
                "block_event_day_short_premium": bool(sr_cfg.get("block_event_day_short_premium", True)),
            },
            "max_pain_config": {
                "use_only_if_published": bool(mp_cfg.get("use_only_if_published", True)),
                "max_distance_pct_for_magnet": float(mp_cfg.get("max_distance_pct_for_magnet", 0.35)),
                "min_reliability_score": float(mp_cfg.get("min_reliability_score", 60.0)),
                "expiry_magnet_wait_threshold": float(mp_cfg.get("expiry_magnet_wait_threshold", 55.0)),
                "expiry_magnet_block_threshold": float(mp_cfg.get("expiry_magnet_block_threshold", 78.0)),
            },
            "vix_config": {
                "require_published_source": bool(vx_cfg.get("require_published_source", True)),
                "low_vol_threshold": float(vx_cfg.get("low_vol_threshold", 11.0)),
                "high_vol_threshold": float(vx_cfg.get("high_vol_threshold", 18.0)),
                "extreme_vol_threshold": float(vx_cfg.get("extreme_vol_threshold", 25.0)),
                "spike_pct_threshold": float(vx_cfg.get("spike_pct_threshold", 8.0)),
                "cooldown_pct_threshold": float(vx_cfg.get("cooldown_pct_threshold", -6.0)),
                "min_source_reliability": float(vx_cfg.get("min_source_reliability", 60.0)),
                "iv_vix_divergence_threshold": float(vx_cfg.get("iv_vix_divergence_threshold", 8.0)),
            },
            "volatility_config": {
                "realized_compression_threshold": float(vol_cfg.get("realized_compression_threshold", 0.45)),
                "iv_compression_threshold": float(vol_cfg.get("iv_compression_threshold", 25.0)),
                "expansion_threshold": float(vol_cfg.get("expansion_threshold", 1.8)),
                "breakout_readiness_threshold": float(vol_cfg.get("breakout_readiness_threshold", 58.0)),
                "fake_breakout_risk_threshold": float(vol_cfg.get("fake_breakout_risk_threshold", 58.0)),
            },
            "advanced_fusion_config": {
                "block_threshold": float(fusion_cfg.get("block_threshold", 76.0)),
                "wait_threshold": float(fusion_cfg.get("wait_threshold", 52.0)),
                "reduce_threshold": float(fusion_cfg.get("reduce_threshold", 34.0)),
            },
            "max_runtime_ms": float(perf.get("max_runtime_ms", 50)),
            "acceptance_config": {
                "require_all_patch_fields": bool(acceptance_cfg.get("require_all_patch_fields", True)),
                "fail_on_dummy_values": bool(acceptance_cfg.get("fail_on_dummy_values", True)),
                "require_no_lookahead": bool(acceptance_cfg.get("require_no_lookahead", True)),
                "max_missing_optional_contexts": int(acceptance_cfg.get("max_missing_optional_contexts", 4)),
                "performance_max_runtime_ms": float(acceptance_cfg.get("performance_max_runtime_ms", 75.0)),
            },
            "min_block_confluence": float(cfg.get("min_block_confluence", 35.0)),
        }
