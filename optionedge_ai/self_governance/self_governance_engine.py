
from __future__ import annotations
from dataclasses import replace
from typing import Any, Dict, Iterable, List, Tuple

from optionedge_ai.contracts.models import ExecutionPlan, OptionLeg
from .models import GovernanceSignal, SelfGovernanceDecision, SelfGovernanceMode, SystemTradingMode
from .system_health_score import SystemHealthScore


def _b(v: Any, default: bool=False) -> bool:
    if isinstance(v, bool): return v
    if v is None: return default
    return str(v).strip().lower() in {"1", "true", "yes", "on", "enabled"}

def _f(v: Any, default: float=0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default

def _i(v: Any, default: int=0) -> int:
    try:
        if v in (None, "", "None", "null"):
            return default
        return int(round(float(v)))
    except Exception:
        return default

class SelfGovernanceEngine:
    """Central non-destructive self-governance controller.

    It consolidates warnings from all institutional modules and degrades risk in
    stages instead of converting every warning into a no-trade. Critical live-risk
    conditions still fail closed. PAPER and LIVE use the same decision model; only
    configured authority decides whether a recommendation blocks or advises.
    """
    CRITICAL_SIGNAL_NAMES = {
        "BROKER_DESYNC", "BROKER_UNREADABLE", "UNRESOLVED_PARTIAL_FILL",
        "STALE_INSTRUMENT_MASTER", "DATA_TRUTH_FAIL", "KILL_SWITCH_ACTIVE",
        "UNPROTECTED_OPEN_TRADE", "LOT_SIZE_INVALID", "GOVERNANCE_AUDIT_ERROR",
    }
    COMPLEX_STRATEGIES = {"RATIO_SPREAD", "SYNTHETIC_FUTURE_ARBITRAGE", "SHORT_STRADDLE", "SHORT_STRANGLE", "CALENDAR_SPREAD", "DIAGONAL_SPREAD"}
    DEFINED_RISK_FAMILIES = {"BULL_CALL_SPREAD", "BEAR_PUT_SPREAD", "BULL_PUT_SPREAD", "BEAR_CALL_SPREAD", "IRON_CONDOR", "IRON_FLY", "DEBIT_SPREAD_MOMENTUM"}

    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.health = SystemHealthScore()

    def _get(self, dotted: str, default: Any=None) -> Any:
        return self.settings.get(dotted, default) if hasattr(self.settings, "get") else default

    def enabled(self) -> bool:
        return _b(self._get("self_governance.enabled", True), True)

    def mode(self) -> str:
        return str(self._get("self_governance.mode", "ADVISORY") or "ADVISORY").upper()

    def evaluate(self, *, decision: Any=None, plan: ExecutionPlan|None=None, mode: str="PAPER", context: Dict[str, Any]|None=None) -> SelfGovernanceDecision:
        ctx = dict(context or {})
        configured_mode = self.mode()
        if not self.enabled() or configured_mode == SelfGovernanceMode.OFF.value:
            return SelfGovernanceDecision(True, "OFF", configured_mode, SystemTradingMode.NORMAL.value, "NO_ACTION", "ALLOW", 1.0, "ALL_STRATEGIES", "Self-governance disabled by config.", "Self-governance is OFF; existing hard risk gates still remain active.", "Use only when you intentionally want to bypass adaptive degradation.", metrics={"system_health_score": 100.0})

        strategy = str(getattr(decision, "selected_strategy", "") or getattr(plan, "strategy_name", "") or "UNKNOWN").upper()
        final_score = _f(getattr(decision, "final_score", 0.0), 0.0)
        metrics = self._collect_metrics(decision, plan, ctx)
        signals = self._build_signals(strategy, final_score, metrics, ctx)
        health_score = self.health.calculate(metrics)
        metrics["system_health_score"] = health_score
        system_mode = self._system_mode(signals, health_score)
        action, trade_permission, size_multiplier, strategy_scope = self._action_for(system_mode, strategy, final_score)

        critical = [s for s in signals if s.name in self.CRITICAL_SIGNAL_NAMES or s.severity.upper() == "CRITICAL"]
        should_block = self._should_block(configured_mode, str(mode).upper(), system_mode, critical)
        if should_block:
            approved = False
            action = "PAUSE_TRADING" if system_mode in {SystemTradingMode.EMERGENCY.value, SystemTradingMode.PAUSED.value} else action
            trade_permission = "BLOCK_NEW_TRADES"
        else:
            approved = True

        reason = self._reason(system_mode, signals, health_score)
        plain = self._plain(system_mode, trade_permission, size_multiplier, strategy_scope, reason)
        next_action = self._next_action(system_mode, trade_permission, size_multiplier, strategy_scope)
        return SelfGovernanceDecision(
            approved=approved,
            status="APPROVED" if approved else "BLOCKED",
            configured_mode=configured_mode,
            system_mode=system_mode,
            action=action,
            trade_permission=trade_permission,
            size_multiplier=round(float(size_multiplier), 4),
            strategy_scope=strategy_scope,
            reason=reason,
            plain_english_summary=plain,
            next_action=next_action,
            signals=signals,
            metrics=metrics,
        )

    def _collect_metrics(self, decision: Any, plan: ExecutionPlan|None, ctx: Dict[str, Any]) -> Dict[str, Any]:
        risk = getattr(decision, "risk_snapshot", None)
        rr = getattr(decision, "risk_reward", None)
        chart = getattr(decision, "chart_snapshot", None)
        chart_meta = getattr(chart, "metadata", {}) or {}
        pred = chart_meta.get("market_prediction", {}) if isinstance(chart_meta, dict) else {}
        return {
            "data_truth_score": _f(ctx.get("data_truth_score"), 100.0),
            "data_truth_status": str(ctx.get("data_truth_status", "SAFE")),
            "execution_quality_score": _f(ctx.get("execution_quality_score"), 80.0),
            "broker_truth_status": str(ctx.get("broker_truth_status", "SAFE")),
            "portfolio_heat_pct": _f(ctx.get("portfolio_heat_pct", getattr(risk, "portfolio_heat_pct", 0.0)), 0.0),
            "max_portfolio_heat_pct": _f(self._get("self_governance.thresholds.max_portfolio_heat_pct", self._get("portfolio_risk.max_portfolio_heat_pct", 12.0)), 12.0),
            "edge_confidence": _f(ctx.get("edge_confidence", ctx.get("research_confidence", 70.0)), 70.0),
            "slippage_risk_pct": _f(ctx.get("slippage_risk_pct"), 0.0),
            "max_slippage_risk_pct": _f(self._get("self_governance.thresholds.max_slippage_risk_pct", 0.9), 0.9),
            "loss_cluster_count": _i(ctx.get("loss_cluster_count", ctx.get("recent_loss_cluster", 0)), 0),
            "winning_streak_count": _i(ctx.get("winning_streak_count", 0), 0),
            "final_score": _f(getattr(decision, "final_score", 0.0), 0.0),
            "probability_of_profit": _f(getattr(rr, "probability_of_profit", 0.0), 0.0),
            "premium_decay_risk": str(pred.get("premium_decay_risk", ctx.get("premium_decay_risk", "UNKNOWN"))).upper(),
            "strategy": str(getattr(decision, "selected_strategy", getattr(plan, "strategy_name", "UNKNOWN")) or "UNKNOWN").upper(),
        }

    def _build_signals(self, strategy: str, final_score: float, metrics: Dict[str, Any], ctx: Dict[str, Any]) -> List[GovernanceSignal]:
        sig: List[GovernanceSignal] = []
        if str(ctx.get("kill_switch_active", "")).upper() in {"TRUE", "YES", "ACTIVE"}:
            sig.append(GovernanceSignal("KILL_SWITCH_ACTIVE", "CRITICAL", True, False, "Kill-switch is active.", "PAUSE_TRADING"))
        if str(metrics.get("data_truth_status", "SAFE")).upper() in {"BLOCKED", "ERROR", "UNSAFE", "FAIL"} or _f(metrics.get("data_truth_score"), 100.0) < _f(self._get("self_governance.thresholds.min_data_truth_score", 70.0), 70.0):
            sig.append(GovernanceSignal("DATA_TRUTH_FAIL", "CRITICAL", metrics.get("data_truth_score"), self._get("self_governance.thresholds.min_data_truth_score", 70.0), "Market data truth is not reliable enough.", "PAUSE_TRADING"))
        if str(metrics.get("broker_truth_status", "SAFE")).upper() in {"BLOCKED", "MISMATCH", "UNREADABLE", "ERROR"}:
            sig.append(GovernanceSignal("BROKER_DESYNC", "CRITICAL", metrics.get("broker_truth_status"), "SAFE", "Internal and broker truth are not aligned.", "PAUSE_TRADING"))
        if _f(metrics.get("portfolio_heat_pct"), 0.0) > _f(metrics.get("max_portfolio_heat_pct"), 12.0):
            sig.append(GovernanceSignal("PORTFOLIO_HEAT_HIGH", "HIGH", metrics.get("portfolio_heat_pct"), metrics.get("max_portfolio_heat_pct"), "Portfolio heat is above configured comfort.", "REDUCE_SIZE"))
        if _f(metrics.get("execution_quality_score"), 80.0) < _f(self._get("self_governance.thresholds.min_execution_quality_score", 55.0), 55.0):
            sig.append(GovernanceSignal("EXECUTION_QUALITY_WEAK", "MEDIUM", metrics.get("execution_quality_score"), self._get("self_governance.thresholds.min_execution_quality_score", 55.0), "Execution quality is weak; avoid aggressive orders.", "REDUCE_SIZE"))
        if _i(metrics.get("loss_cluster_count"), 0) >= _i(self._get("self_governance.thresholds.loss_cluster_count", 3), 3):
            sig.append(GovernanceSignal("LOSS_CLUSTER", "HIGH", metrics.get("loss_cluster_count"), self._get("self_governance.thresholds.loss_cluster_count", 3), "Recent loss cluster detected; throttle risk.", "REDUCE_SIZE"))
        if _f(metrics.get("edge_confidence"), 70.0) < _f(self._get("self_governance.thresholds.min_edge_confidence", 45.0), 45.0):
            sig.append(GovernanceSignal("EDGE_CONFIDENCE_WEAK", "MEDIUM", metrics.get("edge_confidence"), self._get("self_governance.thresholds.min_edge_confidence", 45.0), "Strategy evidence is weak; prefer paper/reduced risk.", "PAPER_OR_REDUCED_SIZE"))
        if metrics.get("premium_decay_risk") in {"HIGH", "EXTREME"} and strategy in {"BULL_CALL_SPREAD", "BEAR_PUT_SPREAD", "DEBIT_SPREAD_MOMENTUM"}:
            sig.append(GovernanceSignal("PREMIUM_DECAY_RISK", "MEDIUM", metrics.get("premium_decay_risk"), "LOW/MEDIUM", "Premium decay risk is high for debit strategy.", "DEFINED_RISK_ONLY"))
        return sig

    def _system_mode(self, signals: List[GovernanceSignal], health_score: float) -> str:
        if any(s.severity.upper() == "CRITICAL" for s in signals):
            return SystemTradingMode.EMERGENCY.value
        if any(s.action in {"PAUSE_TRADING", "BLOCK_NEW_TRADES"} for s in signals):
            return SystemTradingMode.PAUSED.value
        if any(s.severity.upper() == "HIGH" for s in signals) or health_score < _f(self._get("self_governance.mode_thresholds.defensive_below", 62.0), 62.0):
            return SystemTradingMode.DEFENSIVE.value
        if signals or health_score < _f(self._get("self_governance.mode_thresholds.caution_below", 78.0), 78.0):
            return SystemTradingMode.CAUTION.value
        return SystemTradingMode.NORMAL.value

    def _action_for(self, system_mode: str, strategy: str, final_score: float) -> Tuple[str, str, float, str]:
        if system_mode == SystemTradingMode.NORMAL.value:
            return "ALLOW", "ALLOW", 1.0, "ALL_ELIGIBLE_STRATEGIES"
        if system_mode == SystemTradingMode.CAUTION.value:
            mult = _f(self._get("self_governance.capital_throttle.caution_size_multiplier", 0.75), 0.75)
            if _b(self._get("self_governance.no_trade_protection.allow_b_grade_trades_in_normal", True), True):
                return "CAUTION_ALLOW", "ALLOW_WITH_WARNINGS", mult, "A_AND_B_GRADE_TRADES"
            return "CAUTION_REVIEW", "ALLOW_A_GRADE_ONLY", mult, "A_GRADE_ONLY"
        if system_mode == SystemTradingMode.DEFENSIVE.value:
            mult = _f(self._get("self_governance.capital_throttle.defensive_size_multiplier", 0.50), 0.50)
            if _b(self._get("self_governance.allow_reduced_size_in_defensive", True), True):
                return "DEFENSIVE_REDUCE_SIZE", "ALLOW_REDUCED_SIZE", mult, "DEFINED_RISK_A_GRADE_ONLY"
            return "DEFENSIVE_ADVISORY", "ADVISORY_ONLY", 1.0, "DEFINED_RISK_ONLY"
        if system_mode == SystemTradingMode.PAUSED.value:
            return "PAUSE_NEW_TRADES", "BLOCK_NEW_TRADES", 0.0, "NO_NEW_TRADES"
        return "EMERGENCY_PAUSE", "BLOCK_NEW_TRADES", 0.0, "NO_NEW_TRADES"

    def _should_block(self, configured_mode: str, runtime_mode: str, system_mode: str, critical: List[GovernanceSignal]) -> bool:
        if critical and _b(self._get("self_governance.emergency_always_blocks", True), True):
            return True
        if configured_mode == SelfGovernanceMode.FAIL_CLOSED.value and system_mode in {SystemTradingMode.PAUSED.value, SystemTradingMode.EMERGENCY.value}:
            return True
        if configured_mode == SelfGovernanceMode.LIVE_GATE.value and system_mode in {SystemTradingMode.PAUSED.value, SystemTradingMode.EMERGENCY.value}:
            return True
        if configured_mode == SelfGovernanceMode.PAPER_GATE.value and runtime_mode in {"PAPER", "LIVE", "RESTRICTED"} and system_mode in {SystemTradingMode.PAUSED.value, SystemTradingMode.EMERGENCY.value}:
            return True
        return False

    def _reason(self, system_mode: str, signals: List[GovernanceSignal], health_score: float) -> str:
        if not signals:
            return f"System health score {health_score:.1f}; no degradation needed."
        return f"System mode {system_mode}; " + "; ".join([s.reason for s in signals[:4]])

    def _plain(self, system_mode: str, permission: str, mult: float, scope: str, reason: str) -> str:
        if system_mode == SystemTradingMode.NORMAL.value:
            return "The system is operating normally. Existing risk, data, execution and broker gates still remain active."
        if system_mode == SystemTradingMode.CAUTION.value:
            return f"The system is cautious but not paused. It can still trade suitable opportunities, with size multiplier {mult:.2f}, because: {reason}"
        if system_mode == SystemTradingMode.DEFENSIVE.value:
            return f"The system is defensive. It should prefer defined-risk, high-quality trades and reduce size instead of becoming tradeless. Current scope: {scope}. Reason: {reason}"
        if system_mode == SystemTradingMode.PAUSED.value:
            return f"New trades are paused until the blocking issue is fixed. Reason: {reason}"
        return f"Emergency protection is active. The system should not open new trades until broker/data/execution truth is safe. Reason: {reason}"

    def _next_action(self, system_mode: str, permission: str, mult: float, scope: str) -> str:
        if permission == "BLOCK_NEW_TRADES":
            return "Do not open a new trade. Fix the critical issue, then let the normal scan run again."
        if system_mode == SystemTradingMode.DEFENSIVE.value:
            return f"Allow only strong defined-risk opportunities. Use reduced size multiplier {mult:.2f}; avoid complex or weak-edge strategies."
        if system_mode == SystemTradingMode.CAUTION.value:
            return f"Continue scanning. Prefer A/B-grade trades and watch for repeated warnings. Size multiplier: {mult:.2f}."
        return "Continue normal scan and execution flow."

    def apply_size_multiplier(self, plan: ExecutionPlan, multiplier: float) -> ExecutionPlan:
        """Return a lot-safe reduced plan. Never creates invalid arbitrary quantities.

        If the trade is already one lot and cannot be reduced without becoming 0,
        it keeps the original minimum executable lot so the system does not become
        needlessly tradeless.
        """
        if plan is None or multiplier >= 0.999 or multiplier <= 0:
            return plan
        new_legs: List[OptionLeg] = []
        for leg in plan.legs:
            lot = max(1, _i(getattr(leg, "lot_size", None), 1))
            qty = max(lot, _i(getattr(leg, "quantity", 0), lot))
            lots = max(1, qty // lot)
            reduced_lots = max(1, int(lots * float(multiplier)))
            new_qty = reduced_lots * lot
            new_legs.append(replace(leg, quantity=new_qty))
        remarks = list(plan.remarks or []) + [f"Self-governance size multiplier applied: {multiplier:.2f}"]
        return replace(plan, legs=new_legs, remarks=remarks)
