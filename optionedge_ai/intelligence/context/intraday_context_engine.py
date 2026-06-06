from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .cpr_context_engine import CPRContextEngine
from .pivot_context_engine import PivotContextEngine
from .vwap_context_engine import VWAPContextEngine
from .opening_range_playbook_engine import OpeningRangePlaybookEngine
from .market_profile_context_engine import MarketProfileContextEngine
from .day_type_classifier import DayTypeClassifier


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


@dataclass
class IntradayContextResult:
    status: str
    vwap_cpr_pivot_agreement: str
    day_type: str
    context_bias: str
    warnings: list[str]
    cpr_state: str = "UNKNOWN"
    cpr_width_type: str = "UNKNOWN"
    cpr_breakout_status: str = "UNKNOWN"
    pivot_context: str = "UNKNOWN"
    vwap_state: str = "UNKNOWN"
    vwap_slope: str = "UNKNOWN"
    opening_range_status: str = "UNKNOWN"
    gap_playbook: str = "UNKNOWN"
    market_profile_state: str = "UNKNOWN"
    poc_vah_val_context: str = "UNKNOWN"
    intraday_context_data_quality: str = "UNKNOWN"
    intraday_context_decision_impact: str = "NEUTRAL"
    explanation: list[str] = field(default_factory=list)
    components: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class IntradayContextEngine:
    """Institutional P1 intraday context orchestrator over already-published truth rows.

    The engine does not fetch broker/Kite/history data and never fabricates CPR/ORB/VWAP/profile
    values. Missing rows are surfaced as INSUFFICIENT_DATA with explanations.
    """

    def __init__(self, *, opening_range_minutes: int = 15, min_data_quality_score: float = 50.0) -> None:
        self.cpr = CPRContextEngine()
        self.pivot = PivotContextEngine()
        self.vwap = VWAPContextEngine()
        self.opening_range = OpeningRangePlaybookEngine(opening_range_minutes)
        self.market_profile = MarketProfileContextEngine()
        self.day_type = DayTypeClassifier()
        self.min_data_quality_score = min_data_quality_score

    def evaluate(self, rows: list[dict[str, Any]] | None = None, *, current_price: float | None = None) -> IntradayContextResult:
        rows = rows or []
        if not rows:
            return IntradayContextResult(
                "INSUFFICIENT_DATA", "UNKNOWN", "INSUFFICIENT_DATA", "NEUTRAL", ["No published intraday context/candle rows available"],
                intraday_context_data_quality="INSUFFICIENT", intraday_context_decision_impact="NEUTRAL",
                explanation=["No CPR/VWAP/ORB/pivot/profile values fabricated"],
            )
        cpr = self.cpr.evaluate(rows, current_price=current_price)
        pivot = self.pivot.evaluate(rows, current_price=current_price)
        vwap = self.vwap.evaluate(rows, current_price=current_price)
        orb = self.opening_range.evaluate(rows, current_price=current_price)
        profile = self.market_profile.evaluate(rows, current_price=current_price)
        day = self.day_type.classify(
            cpr_state=cpr.cpr_breakout_status,
            cpr_width_type=cpr.cpr_width_type,
            vwap_state=vwap.vwap_state,
            opening_range_status=orb.opening_range_status,
            market_profile_state=profile.market_profile_state,
            gap_playbook=orb.gap_playbook,
        )
        components = {
            "cpr": cpr.to_dict(), "pivot": pivot.to_dict(), "vwap": vwap.to_dict(),
            "opening_range": orb.to_dict(), "market_profile": profile.to_dict(), "day_type": day.to_dict(),
        }
        ok_count = sum(1 for x in [cpr.data_quality, pivot.data_quality, vwap.data_quality, orb.data_quality, profile.data_quality] if x == "OK")
        warnings: list[str] = []
        explanation = cpr.explanation + pivot.explanation + vwap.explanation + orb.explanation + profile.explanation + day.explanation
        if ok_count == 0:
            status = "INSUFFICIENT_DATA"
            quality = "INSUFFICIENT"
        elif ok_count < 3:
            status = "PARTIAL_CONTEXT"
            quality = "PARTIAL"
            warnings.append("Intraday context is partial; confidence reduced without fake assumptions")
        else:
            status = "OK"
            quality = "OK"
        bullish_votes = sum(str(x).upper().startswith("BOOST_BULL") for x in [cpr.decision_impact, vwap.decision_impact, orb.decision_impact, profile.decision_impact, day.decision_impact])
        bearish_votes = sum(str(x).upper().startswith("BOOST_BEAR") for x in [cpr.decision_impact, vwap.decision_impact, orb.decision_impact, profile.decision_impact, day.decision_impact])
        wait_votes = sum(str(x).upper().startswith("WAIT") or "REDUCE" in str(x).upper() for x in [cpr.decision_impact, pivot.decision_impact, vwap.decision_impact, orb.decision_impact, profile.decision_impact, day.decision_impact])
        if bullish_votes > bearish_votes and bullish_votes >= 2:
            agreement, bias, impact = "BULLISH_CONTEXT", "BULLISH", "BOOST_BULLISH"
        elif bearish_votes > bullish_votes and bearish_votes >= 2:
            agreement, bias, impact = "BEARISH_CONTEXT", "BEARISH", "BOOST_BEARISH"
        elif wait_votes >= 2:
            agreement, bias, impact = "MIXED_OR_BALANCED_CONTEXT", "NEUTRAL", "WAIT_OR_REDUCE"
        else:
            agreement, bias, impact = "MIXED_CONTEXT", "NEUTRAL", "NEUTRAL"
        return IntradayContextResult(
            status=status,
            vwap_cpr_pivot_agreement=agreement,
            day_type=day.day_type,
            context_bias=bias,
            warnings=warnings,
            cpr_state=cpr.cpr_state,
            cpr_width_type=cpr.cpr_width_type,
            cpr_breakout_status=cpr.cpr_breakout_status,
            pivot_context=pivot.pivot_context,
            vwap_state=vwap.vwap_state,
            vwap_slope=vwap.vwap_slope,
            opening_range_status=orb.opening_range_status,
            gap_playbook=orb.gap_playbook,
            market_profile_state=profile.market_profile_state,
            poc_vah_val_context=profile.poc_vah_val_context,
            intraday_context_data_quality=quality,
            intraday_context_decision_impact=impact,
            explanation=explanation,
            components=components,
        )
