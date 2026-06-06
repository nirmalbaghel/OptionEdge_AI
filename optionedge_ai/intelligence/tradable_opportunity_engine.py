from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .trend_maturity_late_entry_detector import TrendMaturityResult
from .utils import clamp, safe_float


@dataclass
class TradableOpportunityResult:
    status: str
    approved: bool
    score: float
    direction_score: float
    tradability_score: float
    market_view: str
    action: str
    next_action: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    dashboard: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "status": self.status,
            "approved": self.approved,
            "score": round(float(self.score), 4),
            "direction_score": round(float(self.direction_score), 4),
            "tradability_score": round(float(self.tradability_score), 4),
            "market_view": self.market_view,
            "action": self.action,
            "next_action": self.next_action,
            "reasons": list(self.reasons),
            "warnings": list(self.warnings),
            "dashboard": dict(self.dashboard),
        }


class TradableOpportunityEngine:
    """Separates market direction from executable trade-worthiness.

    A bullish/bearish view is only an input. This engine requires data safety,
    executable pricing, risk/reward, premium safety, and late-entry quality to
    remain acceptable before it labels the setup TRADE_WORTHY.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.min_trade_worthy_score = self._get_float("tradable_opportunity.min_trade_worthy_score", 68.0)

    def evaluate(
        self,
        *,
        instrument: str,
        strategy_name: str,
        market_view: str,
        chart: Any = None,
        prediction: Dict[str, Any] | None = None,
        rr: Any = None,
        executable_pricing: Any = None,
        data_ok: bool = True,
        data_reasons: Optional[List[str]] = None,
        trend_maturity: TrendMaturityResult | None = None,
        premium_check: Any = None,
    ) -> TradableOpportunityResult:
        prediction = prediction or {}
        data_reasons = data_reasons or []
        direction_score = self._direction_score(market_view, chart, strategy_name)
        tradability_score = 74.0
        reasons: List[str] = []
        warnings: List[str] = []
        action = "ALLOW"
        next_action = "Continue to final approval gates."

        if not data_ok:
            return self._blocked("NO_TRADE_DATA_UNSAFE", market_view, direction_score, 0.0, ["DATA_UNSAFE", *data_reasons], "Fix data truth before scanning strategies.")

        exe = self._executable_dict(executable_pricing)
        if exe:
            if exe.get("executable") is False:
                return self._blocked("NO_TRADE_EXECUTION_UNSAFE", market_view, direction_score, 0.0, ["EXECUTION_UNSAFE", *list(exe.get("reject_reasons") or []), *list(exe.get("warnings") or [])], "Wait for executable bid/ask/depth or choose another structure.")
            tradability_score += min(10.0, safe_float(exe.get("fill_quality_score"), 50.0) / 12.0)
            exe_rr = safe_float(exe.get("executable_rr"), 0.0)
            if exe_rr and exe_rr < self._get_float("risk_reward.reject_below_rr", 1.0):
                reasons.append("EXECUTABLE_RR_TOO_LOW")
                tradability_score -= 16
        else:
            warnings.append("EXECUTABLE_PRICING_CONTEXT_MISSING")
            tradability_score -= 8

        if rr is not None:
            if not bool(getattr(rr, "approved", False)):
                reasons.append("RR_NOT_APPROVED")
                tradability_score -= 22
            rr_ratio = safe_float(getattr(rr, "rr_ratio", None), 0.0)
            if rr_ratio:
                tradability_score += min(6.0, rr_ratio * 2.0)

        premium_decay = str(prediction.get("premium_decay_risk") or "UNKNOWN").upper()
        premium_momentum = str(prediction.get("premium_momentum") or "UNKNOWN").upper()
        premium_expansion = self._first_float(prediction.get("premium_expansion_pct"), prediction.get("premium_change_pct"))
        if premium_decay in {"HIGH", "EXTREME"} and premium_momentum not in {"STRONG", "VERY_STRONG", "RISING_FAST"}:
            return self._blocked("NO_TRADE_PREMIUM_TRAP", market_view, direction_score, min(tradability_score, 30.0), ["PREMIUM_TRAP_DECAY_HIGH_MOMENTUM_WEAK"], "Wait for premium momentum to prove it can beat theta decay.")
        if premium_expansion is not None and premium_expansion >= self._get_float("tradable_opportunity.max_premium_expansion_pct", 40.0):
            return self._blocked("NO_TRADE_PREMIUM_TRAP", market_view, direction_score, min(tradability_score, 35.0), ["PREMIUM_ALREADY_EXPANDED"], "Avoid chasing inflated premium; wait for cool-off/pullback.")

        if trend_maturity is not None:
            tradability_score = min(tradability_score, safe_float(trend_maturity.score, tradability_score))
            if not trend_maturity.approved:
                status = "NO_TRADE_LATE_ENTRY"
                if trend_maturity.status == "WAIT_FOR_RETEST":
                    status = "WAIT_FOR_BREAKOUT_RETEST"
                elif trend_maturity.status == "LATE_CHASE":
                    status = "WAIT_FOR_PULLBACK"
                elif trend_maturity.status == "PREMIUM_EXPANSION_RISK":
                    status = "NO_TRADE_PREMIUM_TRAP"
                return TradableOpportunityResult(
                    status=status,
                    approved=False,
                    score=round((direction_score * 0.35 + tradability_score * 0.65), 2),
                    direction_score=direction_score,
                    tradability_score=tradability_score,
                    market_view=market_view,
                    action="WAIT" if status.startswith("WAIT") else "NO_TRADE",
                    next_action=trend_maturity.next_action,
                    reasons=sorted(set([status, *trend_maturity.reasons])),
                    warnings=sorted(set(trend_maturity.warnings)),
                    dashboard=self._dashboard(market_view, status, direction_score, tradability_score, trend_maturity.next_action),
                )

        if direction_score < 45 and "BULL" in strategy_name.upper():
            status = "MARKET_BULLISH_BUT_NOT_TRADABLE"
            return self._blocked(status, market_view, direction_score, tradability_score, ["DIRECTION_SCORE_WEAK_FOR_BULLISH_STRUCTURE"], "Do not force bullish structure without directional quality.")
        if direction_score < 45 and "BEAR" in strategy_name.upper():
            status = "MARKET_BEARISH_BUT_NOT_TRADABLE"
            return self._blocked(status, market_view, direction_score, tradability_score, ["DIRECTION_SCORE_WEAK_FOR_BEARISH_STRUCTURE"], "Do not force bearish structure without directional quality.")

        combined = round(direction_score * 0.35 + tradability_score * 0.65, 2)
        status = "TRADE_WORTHY" if combined >= self.min_trade_worthy_score and not reasons else self._directional_not_tradable(market_view)
        approved = status == "TRADE_WORTHY"
        if not approved:
            action = "WAIT"
            next_action = "Wait for pullback/retest or better executable edge."
        if not reasons:
            reasons.append("Market view and trade structure are tradable after Phase 1D checks" if approved else "Market direction exists but tradability edge is insufficient")
        return TradableOpportunityResult(status=status, approved=approved, score=combined, direction_score=direction_score, tradability_score=round(tradability_score, 2), market_view=market_view, action=action, next_action=next_action, reasons=sorted(set(reasons)), warnings=sorted(set(warnings)), dashboard=self._dashboard(market_view, status, direction_score, tradability_score, next_action))

    def _direction_score(self, market_view: str, chart: Any, strategy_name: str) -> float:
        score = safe_float(getattr(chart, "chart_score", 0.0), 0.0) if chart is not None else 50.0
        view = str(market_view or "UNKNOWN").upper()
        strategy = str(strategy_name or "").upper()
        if "BULL" in strategy and "BEAR" in view:
            score -= 25
        if "BEAR" in strategy and "BULL" in view:
            score -= 25
        if "BULL" in strategy and "BULL" in view:
            score += 8
        if "BEAR" in strategy and "BEAR" in view:
            score += 8
        return clamp(score or 50.0)

    def _blocked(self, status: str, market_view: str, direction_score: float, tradability_score: float, reasons: List[str], next_action: str) -> TradableOpportunityResult:
        return TradableOpportunityResult(status=status, approved=False, score=round(direction_score * 0.35 + tradability_score * 0.65, 2), direction_score=direction_score, tradability_score=round(tradability_score, 2), market_view=market_view, action="WAIT" if status.startswith("WAIT") or "BUT_NOT_TRADABLE" in status else "NO_TRADE", next_action=next_action, reasons=sorted(set(reasons)), warnings=[], dashboard=self._dashboard(market_view, status, direction_score, tradability_score, next_action))

    def _directional_not_tradable(self, market_view: str) -> str:
        view = str(market_view or "UNKNOWN").upper()
        if "BEAR" in view:
            return "MARKET_BEARISH_BUT_NOT_TRADABLE"
        return "MARKET_BULLISH_BUT_NOT_TRADABLE"

    def _dashboard(self, market_view: str, status: str, direction_score: float, tradability_score: float, next_action: str) -> Dict[str, Any]:
        return {
            "direction_card": {"market_view": market_view, "direction_score": round(direction_score, 2)},
            "tradable_opportunity_card": {"status": status, "tradability_score": round(tradability_score, 2)},
            "late_entry_detector_card": {"status": status, "next_action": next_action},
            "next_action": next_action,
            "why_rejected_or_wait": status if status != "TRADE_WORTHY" else "PASSED",
        }

    def _executable_dict(self, value: Any) -> Dict[str, Any]:
        if value is None:
            return {}
        if isinstance(value, dict):
            return value
        if hasattr(value, "to_dict"):
            return value.to_dict()
        return {}

    def _first_float(self, *values: Any) -> Optional[float]:
        for v in values:
            try:
                if v in (None, "", "None", "null"):
                    continue
                return float(v)
            except Exception:
                continue
        return None

    def _get_float(self, key: str, default: float) -> float:
        try:
            return float(self.settings.get(key, default)) if self.settings is not None and hasattr(self.settings, "get") else float(default)
        except Exception:
            return float(default)
