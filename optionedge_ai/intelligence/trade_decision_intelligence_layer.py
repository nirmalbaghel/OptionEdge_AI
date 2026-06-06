from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from .decision_explanation_builder import DecisionExplanationBuilder
from .entry_timing_validator import EntryTimingValidator
from .exit_intelligence_engine import ExitIntelligenceEngine
from .market_regime_classifier import MarketRegimeIntelligenceEngine
from .mtf_confirmation_engine import MTFConfirmationEngine
from .trend_day_classifier import TrendDayClassifier
from .lunch_chop_context_analyzer import LunchChopContextAnalyzer
from .trend_continuation_permission_engine import TrendContinuationPermissionEngine
from .adaptive_threshold_engine import AdaptiveThresholdEngine
from .missed_opportunity_analyzer import MissedOpportunityAnalyzer
from .capital_aware_strategy_selector import CapitalAwareStrategySelector
from .premium_quality_engine import PremiumQualityEngine
from .trade_followup_engine import TradeFollowupEngine
from .market_memory_engine import MarketMemoryEngine
from .position_scaling_engine import PositionScalingEngine
from .live_execution_safety_guard import LiveExecutionSafetyGuard
from .profit_opportunity_replay_engine import ProfitOpportunityReplayEngine
from .adaptive_calibration_engine import AdaptiveCalibrationEngine
from .dashboard_decision_explainer import DashboardDecisionExplainer
from .small_capital_risk_allocator_v2 import SmallCapitalRiskAllocatorV2
from .strategy_playbook_engine import StrategyPlaybookEngine
from .live_execution_safety_v2 import LiveExecutionSafetyV2
from .advanced_exit_intelligence_engine import AdvancedExitIntelligenceEngine
from .adaptive_learning_calibrator_v2 import AdaptiveLearningCalibratorV2
from .no_trade_filter import NoTradeFilter
from .option_premium_risk_engine import OptionPremiumRiskEngine
from .orderflow_oi_fusion_engine import OrderflowOIFusionEngine
from .zone_oi_flow_intelligence import ZoneOIFlowIntelligenceEngine
from .risk_approval_engine import RiskApprovalEngine
from .strategy_suitability_engine import StrategySuitabilityEngine
from .trade_quality_scorer import TradeQualityScorer
from .models import IntelligenceCheck, TradeIntelligenceDecision
from .utils import unique_reasons
from optionedge_ai.institutional_proof import StrategyEdgeProofEngine, PreTradeMarketDataGate
from optionedge_ai.data_truth import MarketDataTruthEngine


class TradeDecisionIntelligenceLayer:
    """Hard-gated A-to-Z decision layer for OptionEdge_AI v11.28.

    This layer is deliberately conservative. Its job is not to create more
    trades. Its job is to reject bad/risky trades before execution.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.market_regime = MarketRegimeIntelligenceEngine()
        self.mtf = MTFConfirmationEngine()
        self.strategy_suitability = StrategySuitabilityEngine()
        self.trade_quality = TradeQualityScorer()
        self.trend_day = TrendDayClassifier()
        self.lunch_context = LunchChopContextAnalyzer()
        self.continuation_permission = TrendContinuationPermissionEngine()
        self.adaptive_threshold = AdaptiveThresholdEngine()
        self.missed_opportunity = MissedOpportunityAnalyzer()
        self.capital_aware = CapitalAwareStrategySelector(settings)
        self.premium_quality = PremiumQualityEngine()
        self.trade_followup = TradeFollowupEngine()
        self.market_memory = MarketMemoryEngine()
        self.position_scaling = PositionScalingEngine()
        self.live_guard = LiveExecutionSafetyGuard(settings)
        self.profit_replay = ProfitOpportunityReplayEngine()
        self.adaptive_calibration = AdaptiveCalibrationEngine(settings)
        self.dashboard_explainer = DashboardDecisionExplainer()
        self.small_capital_v2 = SmallCapitalRiskAllocatorV2(settings)
        self.strategy_playbook = StrategyPlaybookEngine()
        self.live_safety_v2 = LiveExecutionSafetyV2(settings)
        self.exit_v2 = AdvancedExitIntelligenceEngine(settings)
        self.learning_v2 = AdaptiveLearningCalibratorV2(settings)
        self.no_trade = NoTradeFilter()
        self.premium = OptionPremiumRiskEngine(settings)
        self.entry = EntryTimingValidator()
        self.orderflow = OrderflowOIFusionEngine()
        self.zone_oi_flow = ZoneOIFlowIntelligenceEngine(settings)
        self.risk = RiskApprovalEngine()
        self.exit = ExitIntelligenceEngine()
        self.explain = DecisionExplanationBuilder()
        self.edge_proof = StrategyEdgeProofEngine(settings)
        self.pre_trade_data_gate = PreTradeMarketDataGate(settings)
        self.data_truth = MarketDataTruthEngine(settings)

    def preflight(self, instrument: str, market: Any, mtf_candles: Dict[str, Any], regime: Any, chain: Any, volatility: Any, chart: Any, prediction: dict | None, professional_context: Any = None) -> TradeIntelligenceDecision:
        market_check = self.market_regime.analyze(instrument, market, regime, volatility, chain, prediction, chart)
        mtf_check = self.mtf.evaluate(mtf_candles, chart, None)
        order_check = self.orderflow.evaluate(market, chain, professional_context, prediction)
        zone_oi_flow_check = self.zone_oi_flow.evaluate(instrument=instrument, market=market, mtf_candles=mtf_candles, chain=chain, professional_context=professional_context, prediction=prediction)
        no_trade = self.no_trade.evaluate([market_check, mtf_check, order_check, zone_oi_flow_check])
        checks = [market_check, mtf_check, order_check, zone_oi_flow_check, no_trade]
        hard = unique_reasons(*(c.reasons for c in checks if not c.approved))
        approved = not hard and no_trade.action != "NO_TRADE"
        quality = round((market_check.score * 0.30 + mtf_check.score * 0.35 + order_check.score * 0.20 + zone_oi_flow_check.score * 0.15), 2)
        explanation = self.explain.build(instrument, None, checks, quality, approved, no_trade.action)
        return TradeIntelligenceDecision(
            timestamp=datetime.now(), instrument=instrument, strategy_name=None,
            approved=approved, action=("ALLOW" if approved else "NO_TRADE"), trade_quality_score=quality,
            hard_reject_reasons=hard, warnings=unique_reasons(*(c.warnings for c in checks)), checks=checks,
            recommended_action=("SCAN_STRATEGIES" if approved else "NO_TRADE"), position_size_hint="NONE",
            explanation=explanation.get("primary_block") if not approved else "Market preflight passed",
            dashboard_summary=explanation,
        )

    def evaluate_candidate(self, *, instrument: str, strategy_profile: Any, market: Any, mtf_candles: Dict[str, Any], regime: Any, chain: Any, volatility: Any, chart: Any, prediction: dict | None = None, professional_context: Any = None, strike: Any = None, rr: Any = None, portfolio_snapshot: Any = None, risk_ok: bool = True, risk_reasons: Optional[List[str]] = None, entry_signal: Any = None, mode: str | None = None, open_positions: Any = None) -> TradeIntelligenceDecision:
        strategy_name = getattr(strategy_profile, "name", str(strategy_profile or "UNKNOWN"))
        market_check = self.market_regime.analyze(instrument, market, regime, volatility, chain, prediction, chart)
        mtf_check = self.mtf.evaluate(mtf_candles, chart, strategy_name)
        suitability_check = self.strategy_suitability.evaluate(strategy_profile, regime, mtf_check, market_check, volatility, prediction)
        premium_check = self.premium.evaluate(strategy_profile, chain, volatility, prediction, strike)
        premium_quality_check = self.premium_quality.evaluate(strategy_profile=strategy_profile, chain=chain, volatility=volatility, strike=strike, prediction=prediction)
        edge_proof_check = self.edge_proof.evaluate_candidate(instrument=instrument, strategy_name=strategy_name, regime=regime, mode=mode)
        # Phase v11.28.30: Institutional Data Truth Layer.
        # This replaces the older narrow bid/ask gate as the primary selected-leg
        # data authority while leaving the older gate available in diagnostics.
        if strike is not None:
            data_truth_result = self.data_truth.evaluate_decision_context(
                instrument=instrument, market=market, chain=chain, mtf=mtf_candles, strike=strike, broker=None
            )
            legacy_data_gate = self.pre_trade_data_gate.evaluate(chain, strike)
        else:
            data_truth_result = None
            legacy_data_gate = None
        data_gate_check = IntelligenceCheck(
            name="institutional_data_truth_layer",
            approved=True if data_truth_result is None else data_truth_result.approved,
            action="ALLOW" if data_truth_result is None or data_truth_result.approved else "REJECT",
            score=100.0 if data_truth_result is None else data_truth_result.data_truth_score,
            severity="INFO" if data_truth_result is None or data_truth_result.approved else "BLOCK",
            reasons=["Data Truth pending until strike selection"] if data_truth_result is None else data_truth_result.reasons,
            warnings=[] if data_truth_result is None else data_truth_result.warnings,
            metrics={"pending": True} if data_truth_result is None else data_truth_result.to_dict() | {"legacy_pre_trade_data_gate": legacy_data_gate.to_dict() if legacy_data_gate else None},
        )
        order_check = self.orderflow.evaluate(market, chain, professional_context, prediction)
        zone_oi_flow_check = self.zone_oi_flow.evaluate(instrument=instrument, strategy_name=strategy_name, market=market, mtf_candles=mtf_candles, chain=chain, professional_context=professional_context, prediction=prediction)
        risk_check = self.risk.evaluate(rr, portfolio_snapshot, risk_ok, risk_reasons) if rr is not None or risk_reasons is not None else IntelligenceCheck("risk_approval_engine", True, "ALLOW", 75.0, "INFO", ["Risk approval pending until strike/RR calculation"], [], {})
        entry_check = self.entry.evaluate(strategy_name, chart, mtf_candles, mtf_check, rr, entry_signal) if entry_signal is not None or rr is not None else IntelligenceCheck("entry_timing_validator", True, "ALLOW", 70.0, "INFO", ["Entry timing pending until RR/entry calculation"], [], {})
        capital_check = self.capital_aware.evaluate(strategy_profile=strategy_profile, chain=chain, strike=strike, rr=rr, portfolio_snapshot=portfolio_snapshot, prediction=prediction, mode=mode)
        quality_check = self.trade_quality.score(mtf_check, market_check, order_check, premium_check, risk_check, entry_check)

        # v11.28.7 profit-protection upgrade:
        # Do not use one static threshold for every market. The system now decides
        # the required score from trend-day quality, lunch pullback context,
        # continuation permission, liquidity, event risk, premium risk, and final
        # gate readiness. This can reduce threshold only for strong trend
        # continuation with protective gates; it can also raise threshold or block.
        trend_day_check = self.trend_day.evaluate(
            instrument=instrument, market=market, mtf_candles=mtf_candles, regime=regime,
            chain=chain, chart=chart, prediction=prediction,
        )
        market_memory_check = self.market_memory.evaluate(market=market, regime=regime, trend_day=trend_day_check, chart=chart, chain=chain, prediction=prediction)
        lunch_check = self.lunch_context.evaluate(
            regime=regime, mtf_check=mtf_check, trend_day=trend_day_check,
            chart=chart, prediction=prediction,
        )
        continuation_check = self.continuation_permission.evaluate(
            strategy_name=strategy_name, mtf_check=mtf_check, trend_day=trend_day_check,
            lunch_context=lunch_check, premium_check=premium_check, risk_check=risk_check,
            entry_check=entry_check, prediction=prediction,
        )
        small_capital_v2_check = self.small_capital_v2.evaluate(
            strategy_profile=strategy_profile, strike=strike, rr=rr, portfolio_snapshot=portfolio_snapshot,
            chain=chain, prediction=prediction, mode=mode, day_context=trend_day_check.metrics,
        )
        playbook_check = self.strategy_playbook.evaluate(
            strategy_profile=strategy_profile, regime=regime, trend_day=trend_day_check,
            lunch_context=lunch_check, capital_check=small_capital_v2_check,
            premium_quality=premium_quality_check, prediction=prediction, chain=chain,
        )
        final_gate_ready = rr is not None and entry_signal is not None
        min_watch_score = float(getattr(self.settings, "get", lambda k, d=None: d)("trade_intelligence.min_watch_score", 75.0))
        min_execute_score = float(getattr(self.settings, "get", lambda k, d=None: d)("trade_intelligence.min_execute_score", 85.0))
        threshold_check = self.adaptive_threshold.evaluate(
            quality_score=quality_check.score,
            base_watch_score=min_watch_score,
            base_execute_score=min_execute_score,
            final_gate_ready=final_gate_ready,
            trend_day=trend_day_check,
            lunch_context=lunch_check,
            continuation=continuation_check,
            market_check=market_check,
            premium_check=premium_check,
            risk_check=risk_check,
            entry_check=entry_check,
            order_check=order_check,
            chain=chain,
            prediction=prediction,
        )

        # Keep hard risk blocks hard, but replace the old static quality block with
        # the adaptive threshold decision. This prevents a strong-trend pullback
        # from being rejected only because static 75/85 thresholds were too rigid.
        followup_check = self.trade_followup.evaluate(strategy_name=strategy_name, quality_score=quality_check.score, threshold_check=threshold_check, entry_check=entry_check, mtf_check=mtf_check, continuation_check=continuation_check, prediction=prediction)
        scaling_check = self.position_scaling.evaluate(strategy_name=strategy_name, trend_day=trend_day_check, continuation=continuation_check, capital_check=capital_check)
        live_guard_check = self.live_guard.evaluate(instrument=instrument, strategy_name=strategy_name, mode=mode, portfolio_snapshot=portfolio_snapshot, open_positions=open_positions or [])
        live_safety_v2_check = self.live_safety_v2.evaluate(instrument=instrument, strategy_name=strategy_name, mode=mode, portfolio_snapshot=portfolio_snapshot, open_positions=open_positions or [])
        replay_check = self.profit_replay.evaluate_rejection(market=market, chart=chart, threshold_check=threshold_check, followup_check=followup_check)
        calibration_check = self.adaptive_calibration.evaluate(mode=mode, threshold_check=threshold_check, replay_check=replay_check, trend_day=trend_day_check, capital_check=capital_check)
        learning_v2_check = self.learning_v2.evaluate(mode=mode, replay_evidence=[replay_check.metrics], trend_context=trend_day_check.metrics)
        no_trade_check = self.no_trade.evaluate([market_check, mtf_check, suitability_check, premium_check, premium_quality_check, edge_proof_check, data_gate_check, capital_check, small_capital_v2_check, playbook_check, order_check, zone_oi_flow_check, risk_check, entry_check, threshold_check, live_guard_check, live_safety_v2_check])
        checks = [market_check, mtf_check, suitability_check, premium_check, premium_quality_check, edge_proof_check, data_gate_check, capital_check, small_capital_v2_check, playbook_check, order_check, zone_oi_flow_check, risk_check, entry_check, quality_check, trend_day_check, market_memory_check, lunch_check, continuation_check, threshold_check, followup_check, scaling_check, live_guard_check, live_safety_v2_check, replay_check, calibration_check, learning_v2_check, no_trade_check]

        static_quality_reasons = {r for r in quality_check.reasons if "below 75 hard threshold" in str(r)}
        hard_groups = []
        for c in checks:
            if not c or c.name == "trade_quality_scorer":
                continue
            if not c.approved:
                hard_groups.append(c.reasons)
        hard = unique_reasons(*hard_groups)
        # Re-add non-static quality reasons only; adaptive_threshold_engine owns score gating now.
        non_static_quality = [r for r in quality_check.reasons if r not in static_quality_reasons and "passed" not in str(r).lower()]
        if non_static_quality and not threshold_check.approved:
            hard = unique_reasons(hard, non_static_quality)
        warnings = unique_reasons(*(c.warnings for c in checks if c))

        hard_risk_block = any((not c.approved and c.severity == "BLOCK") for c in [market_check, mtf_check, suitability_check, premium_check, premium_quality_check, edge_proof_check, data_gate_check, capital_check, small_capital_v2_check, playbook_check, order_check, zone_oi_flow_check, risk_check, entry_check, live_guard_check, live_safety_v2_check] if c)
        base_pass = not hard_risk_block and no_trade_check.action != "NO_TRADE" and threshold_check.approved

        if not base_pass:
            approved = False
            action = "NO_TRADE" if threshold_check.action == "REJECT" or hard_risk_block else "WATCH"
            size_hint = "NONE"
        elif final_gate_ready:
            approved = True
            if threshold_check.action == "ALLOW_REDUCED_SIZE" or continuation_check.action == "ALLOW_REDUCED_SIZE":
                action = "ALLOW_REDUCED_SIZE"
                size_hint = "REDUCED_SIZE_DEFINED_RISK"
            else:
                action = "ALLOW"
                size_hint = "NORMAL_SIZE"
        else:
            approved = True
            action = "CANDIDATE_REVIEW" if threshold_check.action != "ALLOW_REDUCED_SIZE" else "CANDIDATE_REVIEW_REDUCED_SIZE"
            size_hint = "PENDING_FINAL_RISK" if threshold_check.action != "ALLOW_REDUCED_SIZE" else "PENDING_FINAL_RISK_REDUCED_SIZE"

        explanation = self.explain.build(instrument, strategy_name, checks, quality_check.score, approved, action)
        explanation["adaptive_threshold"] = threshold_check.metrics
        explanation["trend_day_context"] = trend_day_check.metrics
        explanation["market_memory"] = market_memory_check.metrics
        explanation["lunch_context"] = lunch_check.metrics
        explanation["continuation_permission"] = continuation_check.metrics
        explanation["capital_aware"] = capital_check.metrics
        explanation["small_capital_v2"] = small_capital_v2_check.metrics
        explanation["strategy_playbook"] = playbook_check.metrics
        explanation["premium_quality"] = premium_quality_check.metrics
        explanation["strategy_edge_proof"] = edge_proof_check.metrics
        explanation["data_truth"] = data_gate_check.metrics
        explanation["pre_trade_data_gate"] = data_gate_check.metrics
        explanation["trade_followup"] = followup_check.metrics
        explanation["position_scaling"] = scaling_check.metrics
        explanation["execution_safety"] = live_guard_check.metrics
        explanation["execution_safety_v2"] = live_safety_v2_check.metrics
        explanation["profit_replay"] = replay_check.metrics
        explanation["zone_oi_flow_intelligence"] = zone_oi_flow_check.metrics
        explanation["adaptive_calibration"] = calibration_check.metrics
        explanation["adaptive_learning_v2"] = learning_v2_check.metrics
        explanation["why_trade_why_no_trade"] = self.dashboard_explainer.build(instrument=instrument, strategy_name=strategy_name, approved=approved, action=action, checks=checks, quality_score=quality_check.score)
        decision = TradeIntelligenceDecision(
            timestamp=datetime.now(), instrument=instrument, strategy_name=strategy_name,
            approved=approved, action=action, trade_quality_score=quality_check.score,
            hard_reject_reasons=hard, warnings=warnings, checks=checks,
            recommended_action=("APPROVE_REDUCED_SIZE_EXECUTION" if approved and action == "ALLOW_REDUCED_SIZE" else ("APPROVE_EXECUTION" if approved and action == "ALLOW" else action)),
            position_size_hint=size_hint,
            explanation=explanation.get("primary_block") if not approved else f"Trade quality {quality_check.score}/100 passed adaptive institutional gates; required={threshold_check.metrics.get('required_score')}",
            dashboard_summary=explanation,
        )
        explanation["missed_opportunity_review"] = self.missed_opportunity.build_hint(decision=decision, checks=checks)
        return decision

    def enrich_exit_plan(self, exit_plan: Any, strategy_name: str, intelligence: TradeIntelligenceDecision | None = None) -> Any:
        context = intelligence.dashboard_summary if intelligence else {}
        exit_plan = self.exit.enrich_exit_plan(exit_plan, strategy_name, context)
        return self.exit_v2.enrich_exit_plan(exit_plan, strategy_name, context)
