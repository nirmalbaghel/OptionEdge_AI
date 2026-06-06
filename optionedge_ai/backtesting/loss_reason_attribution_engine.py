from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


@dataclass(frozen=True)
class LossAttributionResult:
    primary_loss_reason: str
    secondary_loss_reasons: List[str] = field(default_factory=list)
    confidence: float = 0.0
    evidence: List[str] = field(default_factory=list)
    data_truth_warning: str = ""
    backtest_mode: str = "UNKNOWN"
    recommendation: str = ""
    next_fix_area: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class LossReasonAttributionEngine:
    """Root-cause loss attribution for historical replay and trade reports."""

    def attribute(self, *, trade: Dict[str, Any], context: Optional[Dict[str, Any]] = None, backtest_mode: str = "UNKNOWN") -> LossAttributionResult:
        context = context or {}
        evidence: List[str] = []
        reasons: List[str] = []

        mode = str(backtest_mode or context.get("backtest_mode") or context.get("mode") or "UNKNOWN")
        pnl = _f(trade.get("net_pnl") if trade.get("net_pnl") not in (None, "") else trade.get("net_pnl_proxy"), 0.0)
        if pnl >= 0 and not context.get("force_loss_attribution"):
            return LossAttributionResult(
                primary_loss_reason="NO_LOSS",
                confidence=0.95,
                evidence=["Trade net P&L is non-negative."],
                backtest_mode=mode,
                recommendation="No loss attribution required for this trade.",
                next_fix_area="NONE",
            )

        def add(reason: str, msg: str) -> None:
            if reason not in reasons:
                reasons.append(reason)
            evidence.append(msg)

        if mode == "INDEX_PROXY_BACKTEST" or str(trade.get("pnl_mode") or "").upper() == "INDEX_PROXY":
            add("DATA_PROXY_ARTIFACT", "Replay/result uses index-proxy P&L, not exact option premium/spread P&L.")
        if str(context.get("direction_alignment") or trade.get("direction_alignment") or "").upper() == "WRONG":
            add("BAD_DIRECTION", "Market direction did not align with trade direction.")
        if str(context.get("late_entry_status") or trade.get("late_entry_status") or "").upper() in {"LATE_CHASE", "NO_TRADE_LATE_ENTRY"}:
            add("LATE_ENTRY", "Entry was flagged as late/chasing by trend maturity logic.")
        if str(context.get("expiry_quality") or trade.get("expiry_quality") or "").upper() in {"WRONG", "UNSAFE", "THETA_DOMINATED"}:
            add("WRONG_EXPIRY", "Selected expiry was unsafe or theta dominated.")
        if str(context.get("strike_quality") or trade.get("strike_quality") or "").upper() in {"WRONG", "POOR", "UNSAFE"}:
            add("WRONG_STRIKE", "Selected strike was marked poor/wrong by attribution evidence.")
        if str(context.get("spread_width_quality") or trade.get("spread_width_quality") or "").upper() in {"BAD", "POOR", "TOO_NARROW", "TOO_WIDE"}:
            add("BAD_SPREAD_WIDTH", "Spread width/payoff quality was marked poor.")
        if _f(context.get("premium_to_expected_move_pct") or trade.get("premium_to_expected_move_pct"), 0.0) >= 65.0 or str(context.get("premium_risk_status") or trade.get("premium_risk_status") or "").upper() in {"HIGH", "EXTREME", "PREMIUM_TOO_EXPENSIVE"}:
            add("PREMIUM_TOO_EXPENSIVE", "Premium burden was high versus expected move or configured premium risk.")
        if str(context.get("theta_risk_status") or trade.get("theta_risk_status") or "").upper() in {"HIGH", "EXTREME", "THETA_DECAY", "SAME_DAY_THETA_DOMINANCE"} or _f(context.get("theta_loss_pct") or trade.get("theta_loss_pct"), 0.0) >= 20.0:
            add("THETA_DECAY", "Theta/premium decay evidence crossed risk threshold.")
        if str(context.get("iv_crush_status") or trade.get("iv_crush_status") or "").upper() in {"HIGH", "IV_CRUSH"}:
            add("IV_CRUSH", "IV crush evidence was present.")
        if str(context.get("liquidity_status") or trade.get("liquidity_status") or "").upper() in {"WEAK", "UNSAFE", "WIDE_BID_ASK"} or _f(context.get("execution_cost_pct") or trade.get("execution_cost_pct"), 0.0) >= 10.0:
            add("LIQUIDITY_EXECUTION_COST", "Wide spread, weak depth, or high execution cost affected trade quality.")
        if str(context.get("exit_truth_state") or trade.get("exit_truth_state") or "").upper() in {"EXIT_CRITICAL_COLLAPSE", "EXIT_SPREAD_STOP", "SPREAD_COLLAPSE_EXIT_DELAY"}:
            add("SPREAD_COLLAPSE_EXIT_DELAY", "Spread collapse/exit-delay evidence was present.")
        if str(context.get("broker_fill_status") or trade.get("broker_fill_status") or "").upper() in {"MISMATCH", "BROKER_FILL_MISMATCH"}:
            add("BROKER_FILL_MISMATCH", "Broker fill truth did not match internal trade state.")
        if str(context.get("data_truth_status") or trade.get("data_truth_status") or "").upper() in {"UNSAFE", "STALE", "DATA_UNSAFE"}:
            add("DATA_UNSAFE", "Data truth was unsafe/stale during the decision or replay.")
        if str(context.get("protection_status") or trade.get("protection_status") or "").upper() in {"MISSING", "UNSAFE", "EXIT_PROTECTION_MISSING"}:
            add("EXIT_PROTECTION_MISSING", "Exit protection/SL/target verification was missing or unsafe.")
        if str(context.get("fill_verification_status") or trade.get("fill_verification_status") or trade.get("fill_verified") or "").upper() in {"NO", "UNVERIFIED", "FILL_UNVERIFIED"}:
            add("FILL_UNVERIFIED", "Fill verification was not confirmed.")
        if str(context.get("position_match_status") or trade.get("position_match_status") or "").upper() in {"MISMATCH", "POSITION_MISMATCH"} or bool(context.get("position_mismatch") or trade.get("position_mismatch")):
            add("POSITION_MISMATCH", "Broker/internal position mismatch evidence was present.")

        if not reasons:
            add("UNKNOWN", "No specific loss evidence was available beyond negative P&L.")

        primary = self._primary(reasons, mode)
        secondary = [r for r in reasons if r != primary]
        confidence = min(0.95, 0.55 + 0.08 * len(reasons))
        return LossAttributionResult(
            primary_loss_reason=primary,
            secondary_loss_reasons=secondary,
            confidence=round(confidence, 2),
            evidence=evidence,
            data_truth_warning=self._data_warning(mode),
            backtest_mode=mode,
            recommendation=self._recommendation(primary),
            next_fix_area=self._next_fix(primary),
        )

    def _primary(self, reasons: List[str], mode: str) -> str:
        if mode == "INDEX_PROXY_BACKTEST" and "DATA_PROXY_ARTIFACT" in reasons:
            return "DATA_PROXY_ARTIFACT"
        priority = [
            "DATA_UNSAFE", "BROKER_FILL_MISMATCH", "POSITION_MISMATCH", "FILL_UNVERIFIED", "EXIT_PROTECTION_MISSING",
            "SPREAD_COLLAPSE_EXIT_DELAY", "LIQUIDITY_EXECUTION_COST", "THETA_DECAY", "PREMIUM_TOO_EXPENSIVE",
            "LATE_ENTRY", "WRONG_EXPIRY", "WRONG_STRIKE", "BAD_SPREAD_WIDTH", "BAD_DIRECTION", "IV_CRUSH", "DATA_PROXY_ARTIFACT", "UNKNOWN",
        ]
        for p in priority:
            if p in reasons:
                return p
        return reasons[0]

    def _data_warning(self, mode: str) -> str:
        if mode == "INDEX_PROXY_BACKTEST":
            return "Index-proxy estimate only. This is not exact option premium P&L."
        if mode == "PARTIAL_OPTION_DATA_BACKTEST":
            return "Partial option data; loss reason confidence is limited by missing truth layers."
        return ""

    def _recommendation(self, reason: str) -> str:
        return {
            "DATA_PROXY_ARTIFACT": "Collect real option premium candles and option-chain snapshots before treating replay P&L as strategy truth.",
            "LATE_ENTRY": "Tighten trend-maturity and pullback/retest entry rules.",
            "WRONG_EXPIRY": "Review expiry scoring and theta/gamma/move-speed thresholds.",
            "WRONG_STRIKE": "Review strike optimizer delta/liquidity/target-zone scoring.",
            "BAD_SPREAD_WIDTH": "Review candidate spread width and payoff-quality filters.",
            "PREMIUM_TOO_EXPENSIVE": "Tighten premium-vs-expected-move and IV/premium trap controls.",
            "THETA_DECAY": "Reduce same-day/near-expiry long-premium exposure unless move speed proves edge.",
            "LIQUIDITY_EXECUTION_COST": "Tighten bid/ask/depth/fill-quality gates.",
            "SPREAD_COLLAPSE_EXIT_DELAY": "Review spread-value exit thresholds and execution response.",
        }.get(reason, "Review trade evidence and data-truth diagnostics before changing strategy logic.")

    def _next_fix(self, reason: str) -> str:
        return {
            "DATA_PROXY_ARTIFACT": "ProductionEquivalentBacktestEngine / ChronoMarket Vault data",
            "LATE_ENTRY": "TrendMaturityAndLateEntryDetector",
            "WRONG_EXPIRY": "ExpirySelectionEngine",
            "WRONG_STRIKE": "StrikeCombinationOptimizer",
            "BAD_SPREAD_WIDTH": "StrikeCombinationOptimizer",
            "PREMIUM_TOO_EXPENSIVE": "OptionPremiumRiskEngine",
            "THETA_DECAY": "ExpirySelectionEngine + Premium Risk",
            "LIQUIDITY_EXECUTION_COST": "ExecutableSpreadPricingEngine",
            "SPREAD_COLLAPSE_EXIT_DELAY": "SpreadValueExitTruthEngine",
            "BROKER_FILL_MISMATCH": "Broker truth / fill reconciliation",
            "FILL_UNVERIFIED": "Order lifecycle fill verification",
            "POSITION_MISMATCH": "Broker position reconciliation",
        }.get(reason, "Manual audit")
