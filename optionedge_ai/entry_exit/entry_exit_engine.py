from __future__ import annotations
from optionedge_ai.contracts.models import EntrySignal, RiskRewardResult, ExitPlan, ChartIntelligenceSnapshot
from optionedge_ai.chart_intelligence.entry_exit_integration import ChartEntryExitIntegrator


class EntryExitEngine:
    """Strategy-specific entry and exit template engine."""

    def __init__(self):
        self.chart_integrator = ChartEntryExitIntegrator()

    def build_entry(self, spot: float, rr: RiskRewardResult, strategy_name: str, chart: ChartIntelligenceSnapshot | None = None) -> EntrySignal:
        if not rr.approved:
            return EntrySignal(False, "NONE", None, None, None, None, rr.reason, ["RR_NOT_APPROVED"])
        chart_reason = ""
        chart_invalidations = []
        chart_sl = None
        chart_target = None
        if chart and chart.approved:
            chart_reason = f" + chart confirmation {chart.final_direction}({chart.chart_score:.1f})"
            chart_invalidations = ["CHART_PATTERN_INVALIDATION", "MTF_ALIGNMENT_BREAK"]
            chart_sl = chart.invalidation_level
            chart_target = chart.target_level
        if strategy_name in {"long_straddle", "long_strangle", "gamma_scalping", "iv_expansion_breakout"}:
            sl = spot * 0.9965
            target = spot * (1 + min(0.012, 0.0035 * max(1.0, rr.rr_ratio)))
            entry = EntrySignal(True, "LONG_GAMMA_CONFIRMATION", spot, round(chart_sl or sl, 2), round(chart_target or target, 2), {"type": "TRAIL_AFTER_1R", "lock_r": 0.25}, "Long-gamma entry approved" + chart_reason, ["IV_CRUSH", "NO_MOVEMENT_TIME_DECAY", "MTF_BREAKDOWN"] + chart_invalidations)
            return self.chart_integrator.enrich_entry_signal(entry, chart, strategy_name, spot) if chart else entry
        if "spread" in strategy_name or strategy_name in {"bull_call_spread", "bear_put_spread", "bull_put_spread", "bear_call_spread"}:
            direction = -1 if "bear" in strategy_name else 1
            sl = spot * (1 - direction * 0.0035)
            target = spot * (1 + direction * 0.007)
            entry = EntrySignal(True, "DIRECTIONAL_SPREAD_CONFIRMATION", spot, round(chart_sl or sl, 2), round(chart_target or target, 2), {"type": "STRUCTURE_TRAIL", "activate_after_r": 1.0}, "Directional spread entry approved" + chart_reason, ["TREND_INVALIDATION", "OI_REVERSAL", "TIME_STOP"] + chart_invalidations)
            return self.chart_integrator.enrich_entry_signal(entry, chart, strategy_name, spot) if chart else entry
        entry = EntrySignal(True, "SHORT_PREMIUM_CONFIRMATION", spot, chart_sl, chart_target, {"type": "PREMIUM_CAPTURE", "capture_pct": 55}, "Short-premium entry approved" + chart_reason, ["SHORT_DELTA_BREACH", "GAMMA_SPIKE", "OI_WALL_BREAK", "EVENT_RISK"] + chart_invalidations)
        return self.chart_integrator.enrich_entry_signal(entry, chart, strategy_name, spot) if chart else entry

    def build_exit_plan(self, strategy_name: str, rr: RiskRewardResult, chart: ChartIntelligenceSnapshot | None = None) -> ExitPlan:
        if strategy_name in {"iron_condor", "delta_neutral_short_strangle", "delta_neutral_short_straddle", "iron_fly", "vrp_harvesting"}:
            plan = ExitPlan(
                stop_rules=[{"type": "MAX_LOSS_PCT", "value": 0.55}, {"type": "SHORT_LEG_DELTA", "value": 0.38}, {"type": "GAMMA_SPIKE", "value": "HIGH"}],
                target_rules=[{"type": "PREMIUM_CAPTURE", "value": 0.55}, {"type": "EV_DECAY", "value": "EDGE_EXHAUSTED"}],
                time_rules=[{"type": "EOD_EXIT", "time": "15:15"}],
                risk_rules=[{"type": "EVENT_EXIT"}, {"type": "DATA_STALE_EXIT"}],
                adjustment_rules=[{"type": "CONVERT_TO_DEFINED_RISK"}, {"type": "ROLL_THREATENED_SIDE", "enabled": False}],
            )
            return self.chart_integrator.enrich_exit_plan(plan, chart, strategy_name) if chart else plan
        if strategy_name in {"long_straddle", "long_strangle", "gamma_scalping", "iv_expansion_breakout", "backspread"}:
            plan = ExitPlan(
                stop_rules=[{"type": "PREMIUM_DECAY", "value": 0.35}, {"type": "IV_CRUSH", "value": 0.20}, {"type": "NO_MOVEMENT_MINUTES", "value": 30}],
                target_rules=[{"type": "RR_TARGET", "value": max(1.0, min(2.5, rr.rr_ratio))}, {"type": "EXPECTED_MOVE_REACHED"}],
                time_rules=[{"type": "EOD_EXIT", "time": "15:10"}],
                risk_rules=[{"type": "LIQUIDITY_EXIT"}, {"type": "SPREAD_WIDENING_EXIT"}],
                adjustment_rules=[{"type": "DELTA_HEDGE", "enabled": strategy_name == "gamma_scalping"}],
            )
            return self.chart_integrator.enrich_exit_plan(plan, chart, strategy_name) if chart else plan
        plan = ExitPlan(
            stop_rules=[{"type": "UNDERLYING_SL"}, {"type": "SPREAD_VALUE_LOSS", "value": 0.40}],
            target_rules=[{"type": "RR_TARGET", "value": max(1.0, min(2.0, rr.rr_ratio))}],
            time_rules=[{"type": "TIME_STOP", "minutes": 75}, {"type": "EOD_EXIT", "time": "15:12"}],
            risk_rules=[{"type": "REGIME_INVALIDATION"}, {"type": "OI_INVALIDATION"}],
            adjustment_rules=[],
        )
        return self.chart_integrator.enrich_exit_plan(plan, chart, strategy_name) if chart else plan
