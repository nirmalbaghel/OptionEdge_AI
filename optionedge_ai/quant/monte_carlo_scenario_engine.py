from __future__ import annotations

from typing import Any, Dict, List, Optional

from optionedge_ai.contracts.enums import TransactionType
from optionedge_ai.contracts.models import OptionLeg
from optionedge_ai.quant.expected_value_engine import ExpectedValueEngine
from optionedge_ai.quant.models import ScenarioProbabilityReport
from optionedge_ai.quant.option_distribution_model import OptionDistributionModel
from optionedge_ai.quant.scenario_payoff_matrix import ScenarioPayoffMatrix
from optionedge_ai.quant.skew_adjusted_pop_engine import SkewAdjustedPopEngine
from optionedge_ai.quant.tail_risk_engine import TailRiskEngine
from optionedge_ai.quant.transaction_cost_model import TransactionCostModel


class MonteCarloScenarioEngine:
    """Professional POP/EV/scenario gate for multi-leg option strategies.

    Deterministic grid-based integration is used instead of random simulation so
    dry-runs and regression tests remain reproducible. All inputs are dynamic
    market/chain/volatility values supplied by the caller.
    """

    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings
        self.dist = OptionDistributionModel(settings)
        self.cost_model = TransactionCostModel(settings)
        self.payoff = ScenarioPayoffMatrix()
        self.pop_engine = SkewAdjustedPopEngine()
        self.ev_engine = ExpectedValueEngine()
        self.tail = TailRiskEngine()
        self.enabled = bool(self._get("quant_scenario.enabled", True))
        self.fail_closed = bool(self._get("quant_scenario.fail_closed", True))
        self.min_pop = float(self._get("quant_scenario.min_probability_of_profit", self._get("risk_reward.min_probability_of_profit", 0.45)))
        self.min_ev = float(self._get("quant_scenario.min_expected_value", 0.0))
        self.min_expected_r = float(self._get("quant_scenario.min_expected_r", 0.03))
        self.max_tail_risk_score = float(self._get("quant_scenario.max_tail_risk_score", 72.0))
        self.max_prob_50pct_loss = float(self._get("quant_scenario.max_probability_50pct_loss", 0.55))
        self.max_prob_max_loss = float(self._get("quant_scenario.max_probability_max_loss", 0.28))
        self.min_distribution_quality = float(self._get("quant_scenario.min_distribution_quality", 45.0))
        self.same_day_theta_block_ratio = float(self._get("quant_scenario.same_day_theta_dominance_ratio", 0.75))

    def evaluate(
        self,
        *,
        instrument: str,
        strategy: str,
        spot: float,
        legs: List[OptionLeg],
        chain: Any = None,
        volatility_report: Any = None,
        min_rr: float = 1.2,
        min_pop: Optional[float] = None,
    ) -> ScenarioProbabilityReport:
        if not self.enabled:
            return ScenarioProbabilityReport.blocked(instrument, strategy, spot, "QUANT_SCENARIO_DISABLED")
        if not legs:
            return ScenarioProbabilityReport.blocked(instrument, strategy, spot, "NO_LEGS_FOR_SCENARIO_ANALYSIS")
        spot = float(spot or 0.0)
        if spot <= 0:
            return ScenarioProbabilityReport.blocked(instrument, strategy, spot, "INVALID_SPOT_FOR_SCENARIO_ANALYSIS")

        vol_ctx = self._vol_context(chain, volatility_report)
        if vol_ctx["iv"] <= 0:
            return ScenarioProbabilityReport.blocked(instrument, strategy, spot, "IV_UNAVAILABLE_FOR_SCENARIO_ANALYSIS")
        option_rows = getattr(chain, "strikes", []) if chain is not None else []
        costs = self.cost_model.estimate(legs, option_rows)
        grid, weights, dmeta = self.dist.build(spot=spot, legs=legs, implied_vol=vol_ctx["iv"], dte_days=vol_ctx["dte_days"], skew=vol_ctx["skew"])
        if not grid or not weights:
            return ScenarioProbabilityReport.blocked(instrument, strategy, spot, "SCENARIO_DISTRIBUTION_UNAVAILABLE")
        payoffs = self.payoff.payoff_vector(grid, legs, total_cost=costs.total_cost)
        ev = self.ev_engine.weighted_ev(payoffs, weights)
        max_profit = max(payoffs) if payoffs else 0.0
        max_loss = abs(min(payoffs)) if payoffs else 0.0
        p5 = self.tail.weighted_quantile(payoffs, weights, 0.05)
        p50 = self.tail.weighted_quantile(payoffs, weights, 0.50)
        p95 = self.tail.weighted_quantile(payoffs, weights, 0.95)
        pop = self.pop_engine.probability_of_profit(payoffs, weights)
        expected_r = self.ev_engine.expected_r(ev, max_loss)
        cost_adjusted_rr = (p95 / abs(p5)) if p5 < 0 else (max_profit / max_loss if max_loss else 0.0)
        prob_max_loss = self.tail.probability_le(payoffs, weights, -0.90 * max_loss) if max_loss else 0.0
        prob_50_loss = self.tail.probability_le(payoffs, weights, -0.50 * max_loss) if max_loss else 0.0
        target = max(0.25 * max_profit, ev + 0.25 * max_loss) if max_profit > 0 else ev
        stop = -0.50 * max_loss if max_loss else 0.0
        prob_target = self.tail.probability_ge(payoffs, weights, target)
        prob_stop = self.tail.probability_le(payoffs, weights, stop)
        tail_score = self.tail.score(p5, ev, max_loss)
        theta_drag = self._theta_drag(legs, vol_ctx["dte_days"])
        iv_crush_drag = self._iv_crush_drag(legs, vol_ctx)
        theta_ev = ev - theta_drag
        iv_crush_ev = ev - iv_crush_drag
        slip_ev = ev - costs.slippage_cost - costs.impact_cost
        bidask_ev = ev - costs.bid_ask_cost
        same_day_theta_dominance = vol_ctx["dte_days"] <= 1.05 and theta_drag > abs(dmeta.get("expected_move_1sigma", 0.0)) * self.same_day_theta_block_ratio
        quality = min(float(dmeta.get("quality", 0.0)), max(0.0, 100.0 - costs.cost_per_unit * 2.0))
        reasons: List[str] = []
        warnings: List[str] = []
        required_pop = self.min_pop if min_pop is None else float(min_pop)
        if quality < self.min_distribution_quality:
            reasons.append("LOW_SCENARIO_DISTRIBUTION_QUALITY")
        if pop < required_pop:
            reasons.append("LOW_DISTRIBUTION_WEIGHTED_POP")
        if ev <= self.min_ev:
            reasons.append("NEGATIVE_OR_ZERO_COST_ADJUSTED_EV")
        if expected_r < self.min_expected_r:
            reasons.append("LOW_EXPECTED_R")
        if cost_adjusted_rr < float(min_rr):
            reasons.append("LOW_COST_ADJUSTED_RR")
        if tail_score > self.max_tail_risk_score:
            reasons.append("TAIL_RISK_TOO_HIGH")
        if prob_50_loss > self.max_prob_50pct_loss:
            reasons.append("PROBABILITY_OF_50PCT_LOSS_TOO_HIGH")
        if prob_max_loss > self.max_prob_max_loss:
            reasons.append("PROBABILITY_OF_MAX_LOSS_TOO_HIGH")
        if same_day_theta_dominance:
            reasons.append("SAME_DAY_THETA_DECAY_DOMINATES_EXPECTED_MOVE")
        if iv_crush_ev <= 0 and self._is_debit_strategy(legs):
            reasons.append("IV_CRUSH_ADJUSTED_EV_NOT_POSITIVE")
        if costs.total_cost > max(1.0, abs(ev) * 1.5) and ev <= max_loss * 0.05:
            warnings.append("EXECUTION_COSTS_MATERIAL_VS_EDGE")
        approved = not reasons if self.fail_closed else True
        status = "APPROVED" if approved else "BLOCKED"
        sample_idx = sorted(set([0, int(len(grid)*0.05), int(len(grid)*0.25), int(len(grid)*0.5), int(len(grid)*0.75), int(len(grid)*0.95), len(grid)-1]))
        samples = [{"spot": round(grid[i], 2), "weight": round(weights[i], 6), "payoff": round(payoffs[i], 2)} for i in sample_idx if 0 <= i < len(grid)]
        primary = "SCENARIO_EV_APPROVED" if approved else reasons[0]
        return ScenarioProbabilityReport(
            instrument=instrument,
            strategy=strategy,
            spot=round(spot, 2),
            approved=approved,
            status=status,
            severity="INFO" if approved else "BLOCK",
            probability_of_profit=round(pop, 4),
            expected_value=round(ev, 2),
            expected_r=round(expected_r, 4),
            cost_adjusted_rr=round(cost_adjusted_rr, 4),
            probability_of_max_loss=round(prob_max_loss, 4),
            probability_of_50pct_loss=round(prob_50_loss, 4),
            probability_of_target_hit=round(prob_target, 4),
            probability_of_stop_hit=round(prob_stop, 4),
            p5_payoff=round(p5, 2),
            p50_payoff=round(p50, 2),
            p95_payoff=round(p95, 2),
            max_profit=round(max_profit, 2),
            max_loss=round(max_loss, 2),
            tail_risk_score=round(tail_score, 2),
            distribution_quality=round(quality, 2),
            theta_decay_adjusted_ev=round(theta_ev, 2),
            iv_crush_adjusted_ev=round(iv_crush_ev, 2),
            slippage_adjusted_ev=round(slip_ev, 2),
            bid_ask_cost_adjusted_ev=round(bidask_ev, 2),
            same_day_theta_dominance=bool(same_day_theta_dominance),
            expected_move_low=round(float(dmeta.get("expected_move_low", 0.0)), 2),
            expected_move_high=round(float(dmeta.get("expected_move_high", 0.0)), 2),
            primary_reason=primary,
            reasons=["Scenario EV approved"] if approved else reasons,
            warnings=warnings,
            costs=costs.to_dict(),
            scenario_samples=samples,
            diagnostics={**dmeta, **vol_ctx, "target_payoff": round(target, 2), "stop_payoff": round(stop, 2)},
        )

    def _vol_context(self, chain: Any, volatility_report: Any) -> Dict[str, float]:
        vr = volatility_report
        if hasattr(vr, "to_dict"):
            vr = vr.to_dict()
        vr = vr if isinstance(vr, dict) else {}
        iv = self._num(vr.get("atm_iv") or vr.get("implied_vol") or vr.get("implied_volatility"))
        dte = self._num(vr.get("dte_days"))
        skew = self._num(vr.get("put_skew")) - self._num(vr.get("call_skew"))
        if not iv and chain is not None:
            meta = getattr(chain, "metadata", {}) or {}
            vol = meta.get("volatility_intelligence", {}) if isinstance(meta, dict) else {}
            if hasattr(vol, "to_dict"):
                vol = vol.to_dict()
            if isinstance(vol, dict):
                iv = self._num(vol.get("atm_iv"))
                skew = self._num(vol.get("put_skew")) - self._num(vol.get("call_skew"))
        if not dte and chain is not None:
            dte = self._dte_from_expiry(getattr(chain, "expiry", ""))
        if not iv:
            iv = float(self._get("greeks.fallback_iv", 0.18)) if bool(self._get("quant_scenario.allow_config_fallback_iv", False)) else 0.0
        return {"iv": iv, "dte_days": max(1.0/24.0, dte or 1.0), "skew": max(-1.25, min(1.25, skew))}

    def _dte_from_expiry(self, expiry: Any) -> float:
        from datetime import datetime
        try:
            dt = datetime.fromisoformat(str(expiry)[:10])
            return max(1.0/24.0, (dt - datetime.now()).total_seconds() / 86400.0)
        except Exception:
            return float(self._get("quant_scenario.default_dte_days", 1.0))

    def _theta_drag(self, legs: List[OptionLeg], dte_days: float) -> float:
        drag = 0.0
        for leg in legs:
            theta = abs(float(leg.theta or 0.0))
            if theta:
                drag += theta * abs(int(leg.quantity or 0)) * min(1.0, 1.0 / max(dte_days, 1.0/24.0))
        return max(0.0, drag)

    def _iv_crush_drag(self, legs: List[OptionLeg], vol_ctx: Dict[str, float]) -> float:
        shock = float(self._get("quant_scenario.iv_crush_shock_abs", 0.03))
        drag = 0.0
        for leg in legs:
            vega = abs(float(leg.vega or 0.0))
            if vega:
                # Long options lose on IV crush; short options benefit. Use debit/long bias.
                sign = 1.0 if leg.transaction == TransactionType.BUY else -0.35
                drag += vega * abs(int(leg.quantity or 0)) * shock * sign
        return max(0.0, drag)

    def _is_debit_strategy(self, legs: List[OptionLeg]) -> bool:
        cash = 0.0
        for leg in legs:
            sign = 1.0 if leg.transaction == TransactionType.SELL else -1.0
            cash += float(leg.price or 0.0) * int(leg.quantity or 0) * sign
        return cash < 0

    def _num(self, v: Any) -> float:
        try:
            return float(v or 0.0)
        except Exception:
            return 0.0

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default) if self.settings is not None else default
        except Exception:
            return default
