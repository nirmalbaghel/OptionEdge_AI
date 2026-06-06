from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import impact_pressure, sf, to_dict, upper


@dataclass
class AdvancedContextFusionResult:
    advanced_context_status: str = "INSUFFICIENT_DATA"
    advanced_context_score: float = 50.0
    advanced_context_decision_impact: str = "NEUTRAL"
    advanced_context_why_approved: list[str] = field(default_factory=list)
    advanced_context_why_rejected: list[str] = field(default_factory=list)
    advanced_context_why_waiting: list[str] = field(default_factory=list)
    advanced_context_data_quality: str = "INSUFFICIENT"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AdvancedContextFusionEngine:
    """Fuse Patch 1-4 truth fields without creating a parallel decision system."""

    def __init__(self, *, block_threshold: float = 76.0, wait_threshold: float = 52.0, reduce_threshold: float = 34.0) -> None:
        self.block_threshold = float(block_threshold)
        self.wait_threshold = float(wait_threshold)
        self.reduce_threshold = float(reduce_threshold)

    def evaluate(
        self,
        *,
        zone_oi: Any = None,
        intraday: Any = None,
        order_flow: Any = None,
        trap: Any = None,
        premium_risk: Any = None,
        expiry_risk: Any = None,
        strategy_risk: Any = None,
        max_pain: Any = None,
        vix: Any = None,
        volatility: Any = None,
    ) -> AdvancedContextFusionResult:
        z, c, of, tr, pr, er, sr, mp, vx, vol = map(to_dict, (zone_oi, intraday, order_flow, trap, premium_risk, expiry_risk, strategy_risk, max_pain, vix, volatility))
        pressure = 0.0
        boost = 0.0
        why_ok: list[str] = []
        why_bad: list[str] = []
        why_wait: list[str] = []
        for obj, key, label in (
            (pr, "premium_decision_impact", "premium trap"),
            (er, "expiry_decision_impact", "expiry risk"),
            (sr, "strategy_risk_decision_impact", "strategy risk"),
            (mp, "max_pain_decision_impact", "max-pain context"),
            (vx, "vix_decision_impact", "VIX regime"),
            (vol, "volatility_decision_impact", "volatility context"),
            (tr, "trap_decision_impact", "trap/fakeout"),
            (of, "order_flow_decision_impact", "order-flow"),
        ):
            impact = upper(obj.get(key), "NEUTRAL")
            p = impact_pressure(impact)
            if p > 0:
                pressure += p
                (why_bad if impact == "BLOCK" else why_wait).append(f"{label} impact is {impact}.")
            elif p < 0:
                boost += abs(p); why_ok.append(f"{label} supports continuation.")
        if upper(vx.get("vix_spike_status"), "") == "VIX_SPIKE" and upper(pr.get("premium_decision_impact"), "") in {"WAIT", "REDUCE", "BLOCK"} and upper(tr.get("trap_decision_impact"), "") in {"WAIT", "REDUCE", "BLOCK"}:
            pressure += 30; why_bad.append("VIX spike + premium risk + trap/fakeout align against the trade.")
        if upper(mp.get("expiry_magnet_warning"), "NO") == "YES" and upper(c.get("day_type"), "") in {"RANGE_DAY", "MEAN_REVERSION_DAY_CANDIDATE"} and upper(of.get("low_volume_breakout_warning"), "NO") == "YES":
            pressure += 28; why_wait.append("Max-pain magnet + range context + weak volume reduces directional breakout confidence.")
        strategy_text = " ".join(str(sr.get(k, "")) for k in ("strategy", "short_premium_restriction", "strategy_risk_governance_status")).lower()
        if "short" in strategy_text or "credit" in strategy_text or "straddle" in strategy_text or "strangle" in strategy_text or "condor" in strategy_text:
            if upper(vol.get("volatility_expansion_status"), "") == "VOLATILITY_EXPANSION" or upper(vx.get("vix_spike_status"), "") == "VIX_SPIKE":
                pressure += 34; why_bad.append("Volatility expansion/VIX spike is adverse for short-premium strategy risk.")
        missing_optional = 0
        for obj, label in ((mp, "max pain"), (vx, "VIX"), (vol, "volatility")):
            if upper(obj.get("data_quality"), "") in {"INSUFFICIENT", "UNKNOWN"} or upper(obj.get(label.replace(" ", "_") + "_status"), "") in {"UNPUBLISHED", "INSUFFICIENT_DATA"}:
                missing_optional += 1
                why_wait.append(f"{label.title()} context is missing/insufficient; no fake value used.")
        score = max(0.0, min(100.0, 50.0 + boost - pressure * 0.65))
        if pressure >= self.block_threshold:
            impact = "BLOCK"; status = "RISK_ALIGNED_BLOCK"
        elif pressure >= self.wait_threshold:
            impact = "WAIT"; status = "RISK_ALIGNED_WAIT"
        elif pressure >= self.reduce_threshold:
            impact = "REDUCE"; status = "RISK_REDUCTION_REQUIRED"
        elif boost >= 10 and pressure < self.reduce_threshold:
            impact = "BOOST"; status = "CONTEXT_SUPPORTS_TRADE"
        else:
            impact = "NEUTRAL"; status = "NEUTRAL_OR_OPTIONAL_CONTEXT_MISSING"
        dq = "PARTIAL" if missing_optional else "OK"
        return AdvancedContextFusionResult(
            advanced_context_status=status,
            advanced_context_score=round(score, 2),
            advanced_context_decision_impact=impact,
            advanced_context_why_approved=why_ok,
            advanced_context_why_rejected=why_bad,
            advanced_context_why_waiting=why_wait,
            advanced_context_data_quality=dq,
        )
