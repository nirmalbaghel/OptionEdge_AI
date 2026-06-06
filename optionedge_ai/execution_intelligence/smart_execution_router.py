from __future__ import annotations
from dataclasses import replace
from typing import Any, Dict, List

from optionedge_ai.contracts.enums import OrderType, TradingMode
from optionedge_ai.contracts.models import ExecutionPlan
from .adaptive_limit_price_engine import AdaptiveLimitPriceEngine
from .fill_probability_model import FillProbabilityModel
from .impact_cost_estimator import ImpactCostEstimator, pct
from .models import ExecutionStyle, LegMarketQuality, SmartExecutionDecision, now_iso
from .order_slicing_engine import OrderSlicingEngine
from .slippage_guard import SlippageGuard
from .spread_order_planner import SpreadOrderPlanner, _num, _int


class SmartExecutionSafetyError(RuntimeError):
    pass


class SmartExecutionRouter:
    """Desk-style pre-execution quality gate for both PAPER and LIVE.

    It chooses an execution style from actual selected-leg quote/depth data and
    fails closed when quality is insufficient. It does not replace the existing
    decision pipeline; it runs immediately before paper/live execution.
    """

    def __init__(self, settings: Any = None, broker: Any = None) -> None:
        self.settings = settings
        self.broker = broker
        self.planner = SpreadOrderPlanner()
        self.impact = ImpactCostEstimator()
        self.fill_model = FillProbabilityModel()
        self.limit_engine = AdaptiveLimitPriceEngine()
        self.slicer = OrderSlicingEngine()
        self.slippage = SlippageGuard()

    def _get(self, path: str, default: Any = None) -> Any:
        if self.settings is None:
            return default
        try:
            return self.settings.get(path, default)
        except Exception:
            return default

    def evaluate(self, plan: ExecutionPlan) -> SmartExecutionDecision:
        enabled = bool(self._get("smart_execution.enabled", True))
        if not enabled:
            return SmartExecutionDecision(now_iso(), plan.decision_id, plan.instrument, plan.strategy_name, True, "DISABLED", ExecutionStyle.MID_LIMIT.value, 0.0, 0.0, 0.0, 100.0, 0.0, 100.0, 0, 1, plan.order_type.value, "Smart execution disabled by config")

        fail_closed = bool(self._get("smart_execution.fail_closed", True))
        max_spread_pct = float(self._get("smart_execution.max_bid_ask_spread_pct", 4.0))
        max_impact = float(self._get("smart_execution.max_impact_cost_pct", 1.25))
        min_fill = float(self._get("smart_execution.min_fill_probability", 62.0))
        min_quality = float(self._get("smart_execution.min_execution_quality_score", 70.0))
        max_slip = float(self._get("smart_execution.max_expected_slippage_pct", 1.5))
        max_lots_per_slice = int(self._get("smart_execution.max_lots_per_slice", 1))
        allow_market_emergency = bool(self._get("smart_execution.allow_market_only_for_emergency", True))
        require_depth = bool(self._get("smart_execution.require_depth", True))

        leg_reports: List[LegMarketQuality] = []
        reasons: List[str] = []
        worst_spread = 0.0
        worst_impact = 0.0
        min_fill_prob = 100.0
        min_quality_score = 100.0
        slice_count = 1

        for leg in plan.legs:
            q = self.planner.leg_quote(leg, plan, self.broker)
            bid = q.get("bid")
            ask = q.get("ask")
            ref = _num(q.get("reference_price") or q.get("ltp") or getattr(leg, "price", None), 0.0)
            bidf = _num(bid, 0.0)
            askf = _num(ask, 0.0)
            bid_qty = _int(q.get("bid_qty"), 0)
            ask_qty = _int(q.get("ask_qty"), 0)
            age = q.get("quote_age_seconds")
            try:
                age = None if age in (None, "", "None") else float(age)
            except Exception:
                age = None
            spread_pct = pct(askf, bidf) if bidf > 0 and askf > 0 else 999.0
            depth = ask_qty if str(leg.transaction.value).upper() == "BUY" else bid_qty
            depth_ratio = float(depth or 0) / max(float(leg.quantity or 1), 1.0)
            impact_pct = self.impact.estimate_leg_impact_pct(transaction=leg.transaction.value, quantity=leg.quantity, bid=bidf or None, ask=askf or None, bid_qty=bid_qty, ask_qty=ask_qty, reference_price=ref)
            fill_prob = self.fill_model.score(spread_pct=spread_pct, depth_ratio=depth_ratio, quote_age_seconds=age, impact_cost_pct=impact_pct)
            quality = round(max(0.0, min(100.0, (fill_prob * 0.55) + max(0.0, 100-spread_pct*4)*0.2 + max(0.0, 100-impact_pct*8)*0.25)), 2)
            warnings=[]
            if bidf <= 0 or askf <= 0:
                warnings.append("MISSING_BID_ASK")
            if spread_pct > max_spread_pct:
                warnings.append("WIDE_BID_ASK")
            if require_depth and depth_ratio < 1.0:
                warnings.append("INSUFFICIENT_DEPTH")
            if impact_pct > max_impact:
                warnings.append("HIGH_IMPACT_COST")
            if age is None or age > float(self._get("smart_execution.max_quote_age_seconds", 7.0)):
                warnings.append("STALE_OR_UNKNOWN_QUOTE_AGE")
            if warnings:
                reasons.append(f"{leg.tradingsymbol or leg.symbol_hint}:" + ",".join(warnings))
            leg_reports.append(LegMarketQuality(plan.instrument, leg.tradingsymbol or leg.symbol_hint, leg.transaction.value, int(leg.quantity), ref, bidf or None, askf or None, bid_qty, ask_qty, age, round(spread_pct,4), round(depth_ratio,4), round(impact_pct,4), fill_prob, quality, warnings))
            worst_spread = max(worst_spread, spread_pct)
            worst_impact = max(worst_impact, impact_pct)
            min_fill_prob = min(min_fill_prob, fill_prob)
            min_quality_score = min(min_quality_score, quality)
            lot = int(getattr(leg, "lot_size", None) or max(1, leg.quantity))
            slice_count = max(slice_count, self.slicer.slices_for_quantity(int(leg.quantity), lot, max_lots_per_slice))

        fair = self.limit_engine.fair_spread_price(plan.legs)
        expected_slip = round(max(worst_impact, worst_spread/2.0), 4)
        if min_quality_score >= 82 and min_fill_prob >= 78 and expected_slip <= max_slip * 0.45:
            style = ExecutionStyle.PASSIVE_LIMIT
        elif min_quality_score >= 72 and min_fill_prob >= 65 and expected_slip <= max_slip:
            style = ExecutionStyle.MID_LIMIT
        elif min_quality_score >= min_quality and min_fill_prob >= min_fill and expected_slip <= max_slip:
            style = ExecutionStyle.AGGRESSIVE_LIMIT
        elif allow_market_emergency and plan.mode in {TradingMode.RESTRICTED, TradingMode.LIVE} and any("EMERGENCY" in r for r in plan.remarks):
            style = ExecutionStyle.EMERGENCY_MARKET
        else:
            style = ExecutionStyle.BLOCKED

        approved = style != ExecutionStyle.BLOCKED and self.slippage.approved(expected_slip, max_slip)
        if not approved and not reasons:
            reasons.append("Execution quality below configured desk-grade threshold")
        status = "APPROVED" if approved else "BLOCKED"
        order_type = "MARKET" if style == ExecutionStyle.EMERGENCY_MARKET else "LIMIT"
        reason = "Smart execution approved" if approved else "; ".join(reasons[:6])
        decision = SmartExecutionDecision(now_iso(), plan.decision_id, plan.instrument, plan.strategy_name, approved, status, style.value, self.limit_engine.expected_fill_price(fair, style.value), fair, expected_slip, min_fill_prob, worst_impact, min_quality_score, int(self._get("smart_execution.retry_budget", 2)), slice_count, order_type, reason, reasons, [r.to_dict() for r in leg_reports])
        if fail_closed and not decision.approved:
            return decision
        if not fail_closed and not decision.approved:
            return SmartExecutionDecision(**{**decision.to_dict(), "approved": True, "status": "WARN_ONLY", "reason": "WARN_ONLY: " + decision.reason})
        return decision

    def prepare(self, plan: ExecutionPlan) -> tuple[ExecutionPlan, SmartExecutionDecision]:
        decision = self.evaluate(plan)
        if not decision.approved:
            raise SmartExecutionSafetyError(decision.reason)
        # Avoid mutating core flow: preserve legs; only annotate remarks for audit.
        remarks = list(getattr(plan, "remarks", []) or [])
        remarks.append(f"SMART_EXECUTION:{decision.execution_style}:quality={decision.quality_score}:fill={decision.fill_probability}")
        plan.remarks = remarks
        if decision.order_type == "MARKET":
            plan.order_type = OrderType.MARKET
        else:
            plan.order_type = OrderType.LIMIT
        return plan, decision
