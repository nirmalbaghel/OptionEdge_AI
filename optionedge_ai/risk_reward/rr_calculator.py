from __future__ import annotations

from typing import Any, List

from optionedge_ai.contracts.models import ChargesEstimate, OptionLeg, RiskRewardResult
from optionedge_ai.costs.charges import IndianOptionsChargesModel
from optionedge_ai.quant import ProfessionalScenarioEngine


class RiskRewardCalculator:
    """Professional POP/EV/scenario-based options RR gate.

    v11.28.32 replaces the old grid-count POP with a cost-adjusted scenario
    probability engine. It evaluates POP, EV, expected R, p5/p50/p95 payoff,
    max-loss probability, stop/target hit probabilities, bid/ask cost, slippage,
    theta decay and IV-crush adjusted EV. The same implementation is consumed by
    PAPER and LIVE paths through the common decision pipeline.
    """

    def __init__(self, charges_model: IndianOptionsChargesModel | None = None, slippage_pct: float = 0.15, implied_vol: float = 0.18, days_to_expiry: float = 3.0, risk_free_rate: float = 0.065, settings: Any | None = None) -> None:
        self.charges_model = charges_model or IndianOptionsChargesModel()
        self.slippage_pct = slippage_pct
        self.implied_vol = implied_vol
        self.days_to_expiry = days_to_expiry
        self.risk_free_rate = risk_free_rate
        self.settings = settings
        self.scenario_engine = ProfessionalScenarioEngine(settings)

    def evaluate(self, spot: float, legs: List[OptionLeg], min_rr: float = 1.5, min_pop: float = 0.45, *, instrument: str = "", strategy: str = "", chain: Any = None, volatility_report: Any = None) -> RiskRewardResult:
        if not legs:
            return RiskRewardResult(None, None, 0, [], 0, -1, False, "No legs", primary_reject_reason="NO_LEGS", secondary_reject_reasons=["NO_LEGS"], rejection_severity="FATAL")
        spot = float(spot or 0.0)
        if spot <= 0:
            return RiskRewardResult(None, None, 0, [], 0, -1, False, "Invalid spot", primary_reject_reason="INVALID_SPOT", secondary_reject_reasons=["INVALID_SPOT"], rejection_severity="FATAL")

        # Backward compatibility for isolated unit tests: when the full pipeline
        # has not passed a volatility context, use constructor-provided IV/DTE.
        vol_ctx = volatility_report
        if vol_ctx is None:
            vol_ctx = {"atm_iv": self.implied_vol, "dte_days": self.days_to_expiry, "put_skew": 0.0, "call_skew": 0.0}
        report = self.scenario_engine.evaluate(
            instrument=instrument or (legs[0].instrument if legs else "UNKNOWN"),
            strategy=strategy or "UNKNOWN_STRATEGY",
            spot=spot,
            legs=legs,
            chain=chain,
            volatility_report=vol_ctx,
            min_rr=min_rr,
            min_pop=min_pop,
        )
        charges = ChargesEstimate(total=float((report.costs or {}).get("brokerage_and_taxes", 0.0)))
        if report.costs:
            charges.total = float(report.costs.get("brokerage_and_taxes", 0.0))
        flags = [] if report.approved else list(report.reasons or [report.primary_reason])
        reason = (
            f"Professional scenario approved: iv_weighted_pop={report.probability_of_profit:.3f}, EV={report.expected_value:.2f}, "
            f"ExpectedR={report.expected_r:.3f}, CostRR={report.cost_adjusted_rr:.2f}, p5/p50/p95={report.p5_payoff:.2f}/{report.p50_payoff:.2f}/{report.p95_payoff:.2f}"
            if report.approved else
            f"Professional scenario rejected: {report.primary_reason}; iv_weighted_pop={report.probability_of_profit:.3f}, EV={report.expected_value:.2f}, "
            f"ExpectedR={report.expected_r:.3f}, CostRR={report.cost_adjusted_rr:.2f}, TailRisk={report.tail_risk_score:.1f}; flags={','.join(flags)}"
        )
        return RiskRewardResult(
            max_profit=report.max_profit,
            max_loss=report.max_loss,
            rr_ratio=round(report.cost_adjusted_rr, 2),
            breakevens=[],
            probability_of_profit=report.probability_of_profit,
            expected_value=report.expected_value,
            approved=report.approved,
            reason=reason,
            net_expected_value=report.expected_value,
            charges=charges,
            slippage_buffer=float((report.costs or {}).get("slippage_cost", 0.0)) + float((report.costs or {}).get("impact_cost", 0.0)),
            primary_reject_reason="" if report.approved else report.primary_reason,
            secondary_reject_reasons=flags,
            rejection_stage="PROFESSIONAL_POP_EV_SCENARIO",
            rejection_severity="" if report.approved else report.severity,
            expected_r=report.expected_r,
            cost_adjusted_rr=report.cost_adjusted_rr,
            probability_of_max_loss=report.probability_of_max_loss,
            probability_of_50pct_loss=report.probability_of_50pct_loss,
            probability_of_target_hit=report.probability_of_target_hit,
            probability_of_stop_hit=report.probability_of_stop_hit,
            p5_payoff=report.p5_payoff,
            p50_payoff=report.p50_payoff,
            p95_payoff=report.p95_payoff,
            tail_risk_score=report.tail_risk_score,
            distribution_quality=report.distribution_quality,
            theta_decay_adjusted_ev=report.theta_decay_adjusted_ev,
            iv_crush_adjusted_ev=report.iv_crush_adjusted_ev,
            slippage_adjusted_ev=report.slippage_adjusted_ev,
            bid_ask_cost_adjusted_ev=report.bid_ask_cost_adjusted_ev,
            same_day_theta_dominance=report.same_day_theta_dominance,
            expected_move_low=report.expected_move_low,
            expected_move_high=report.expected_move_high,
            scenario_report=report.to_dict(),
        )
