from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List


@dataclass(frozen=True)
class TradeSetupWatchState:
    timestamp: str
    instrument: str
    strategy: str
    watch_state: str
    priority: str
    setup_quality: float
    executable_now: bool
    blocker: str
    next_action: str
    management_summary: str
    required_improvements: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TradeSetupWatchEngine:
    """Converts binary NO_TRADE into professional watch/wait states.

    It does not weaken execution gates. It only explains what the system should
    watch next when a setup is directionally interesting but not executable yet.
    """

    def evaluate(self, *, instrument: str, strategy: str = "", final_score: float = 0.0, reasons: List[str] | None = None, rr: Any = None, candidate: Any = None, chart: Any = None, prediction: Any = None) -> TradeSetupWatchState:
        reasons = [str(r) for r in (reasons or []) if r]
        text = " | ".join(reasons + [str(getattr(candidate, "human_explanation", "") or "")]).lower()
        score = self._num(final_score or getattr(candidate, "final_trade_score", getattr(candidate, "score", 0.0)))
        rr_pop = self._num(getattr(rr, "probability_of_profit", 0.0)) if rr is not None else 0.0
        rr_ev = self._num(getattr(rr, "net_expected_value", getattr(rr, "expected_value", 0.0))) if rr is not None else 0.0
        rr_ratio = self._num(getattr(rr, "rr_ratio", 0.0)) if rr is not None else 0.0

        required: list[str] = []
        state = "NO_TRADE"
        priority = "LOW"
        blocker = reasons[0] if reasons else "No final approval record yet."
        next_action = "Wait for the next scan."

        if "mtf" in text or "higher timeframe" in text or "conflict" in text or "directional strategy cannot pass" in text:
            state = "WAIT_FOR_MTF_ALIGNMENT"
            priority = "HIGH" if score >= 70 else "MEDIUM"
            required = ["Lower timeframe must align with 15m/30m structure.", "Retest/pullback must fail or confirm in the same direction as the active playbook."]
            blocker = "Short timeframe and higher timeframe are not aligned."
            next_action = "Keep the symbol on watch; recheck after the next candle closes and only allow the directional strategy after hard MTF alignment."
        elif "negative" in text or rr_ev < 0:
            state = "WAIT_FOR_EV_POSITIVE"
            priority = "HIGH" if score >= 70 else "MEDIUM"
            required = ["Net expected value must become positive after costs and slippage.", "Premium/spread pricing must improve before execution."]
            blocker = "Setup exists, but the option structure has negative expected value after costs."
            next_action = "Do not execute now; keep as trade setup forming and wait for better option pricing or lower slippage cost."
        elif "pop" in text or rr_pop <= 0:
            state = "WAIT_FOR_POP_REPAIR"
            priority = "HIGH" if score >= 70 else "MEDIUM"
            required = ["POP must be valid and above configured threshold.", "If POP is zero, audit Greeks/IV/option-chain freshness before using it as a hard rejection."]
            blocker = "Probability of profit is too weak or not trustworthy."
            next_action = "Keep watch-only until POP is reliable and above threshold."
        elif "required score" in text or "below" in text or "threshold" in text:
            state = "TRADE_WATCH"
            priority = "MEDIUM"
            required = ["Trade-quality score must cross the adaptive threshold.", "Candle confirmation and premium quality must improve together."]
            blocker = "Setup quality is near the threshold but not strong enough for execution."
            next_action = "Continue scanning; promote only when score and hard gates improve together."
        elif score >= 75:
            state = "TRADE_SETUP_FORMING"
            priority = "MEDIUM"
            required = ["Final risk, RR, MTF, POP/EV and execution gates must all pass in the same scan."]
            blocker = blocker or "High score setup exists but final execution gates did not pass."
            next_action = "Track this setup as forming, not executable. Wait for the missing gate to pass."

        summary = self._summary(instrument, state, strategy, blocker, next_action)
        return TradeSetupWatchState(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            instrument=instrument,
            strategy=strategy or "NO_STRATEGY_SELECTED",
            watch_state=state,
            priority=priority,
            setup_quality=round(score, 2),
            executable_now=False,
            blocker=blocker,
            next_action=next_action,
            management_summary=summary,
            required_improvements=required,
            diagnostics={"rr_pop": rr_pop, "rr_ev": rr_ev, "rr_ratio": rr_ratio, "raw_reasons": reasons[:10]},
        )

    def _summary(self, instrument: str, state: str, strategy: str, blocker: str, next_action: str) -> str:
        return f"{instrument} is not executable now. State: {state}. Candidate: {strategy or 'none'}. Blocker: {blocker} Next action: {next_action}"

    def _num(self, value: Any) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0
