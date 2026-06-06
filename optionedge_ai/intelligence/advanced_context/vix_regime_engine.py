from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import clamp, first, sf, upper


@dataclass
class VIXRegimeResult:
    india_vix_status: str = "INSUFFICIENT_DATA"
    india_vix_value: float | None = None
    vix_regime: str = "INSUFFICIENT_DATA"
    vix_spike_status: str = "UNKNOWN"
    vix_cooldown_status: str = "UNKNOWN"
    vix_source_reliability: float = 0.0
    iv_vs_vix_divergence: str = "UNKNOWN"
    vix_decision_impact: str = "NEUTRAL"
    vix_explanation: list[str] = field(default_factory=list)
    data_quality: str = "INSUFFICIENT"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VIXRegimeEngine:
    """India VIX reliability/regime context. VIX changes sizing/risk context, not entries."""

    def __init__(
        self,
        *,
        require_published_source: bool = True,
        low_vol_threshold: float = 11.0,
        high_vol_threshold: float = 18.0,
        extreme_vol_threshold: float = 25.0,
        spike_pct_threshold: float = 8.0,
        cooldown_pct_threshold: float = -6.0,
        min_source_reliability: float = 60.0,
        iv_vix_divergence_threshold: float = 8.0,
    ) -> None:
        self.require_published_source = bool(require_published_source)
        self.low_vol_threshold = float(low_vol_threshold)
        self.high_vol_threshold = float(high_vol_threshold)
        self.extreme_vol_threshold = float(extreme_vol_threshold)
        self.spike_pct_threshold = float(spike_pct_threshold)
        self.cooldown_pct_threshold = float(cooldown_pct_threshold)
        self.min_source_reliability = float(min_source_reliability)
        self.iv_vix_divergence_threshold = float(iv_vix_divergence_threshold)

    def evaluate(self, *, vix_context: dict[str, Any] | None = None, iv_context: dict[str, Any] | None = None) -> VIXRegimeResult:
        ctx = vix_context or {}
        iv_ctx = iv_context or {}
        vix = sf(first(ctx, names=("india_vix_value", "india_vix", "vix", "vix_value"), default=0.0))
        status = upper(first(ctx, names=("india_vix_status", "vix_status", "source_status", "status"), default=""), "")
        published = status in {"PUBLISHED", "TRUSTED", "VERIFIED", "OK"} or bool(first(ctx, names=("vix_published", "published"), default=False))
        if vix <= 0 or (self.require_published_source and not published):
            return VIXRegimeResult(
                vix_explanation=["India VIX is not published by trusted data truth; VIX regime remains insufficient and is not fabricated."],
            )
        reliability_raw = first(ctx, names=("vix_source_reliability", "source_reliability", "reliability", "trust_score"), default=None)
        reliability = clamp(sf(reliability_raw, 50.0 if reliability_raw is None else 0.0))
        prev = sf(first(ctx, names=("previous_india_vix", "previous_vix", "prev_vix"), default=0.0))
        change_pct = ((vix - prev) / prev * 100.0) if prev > 0 else sf(first(ctx, names=("vix_change_pct", "india_vix_change_pct"), default=0.0))
        if vix >= self.extreme_vol_threshold:
            regime = "EXTREME_VOL"
        elif vix >= self.high_vol_threshold:
            regime = "HIGH_VOL"
        elif vix <= self.low_vol_threshold:
            regime = "LOW_VOL"
        else:
            regime = "NORMAL_VOL"
        spike = "VIX_SPIKE" if change_pct >= self.spike_pct_threshold else "NO_SPIKE"
        cooldown = "VIX_COOLDOWN" if change_pct <= self.cooldown_pct_threshold else "NO_COOLDOWN"
        iv = sf(first(iv_ctx, ctx, names=("atm_iv", "iv", "implied_volatility", "iv_percent", "average_iv"), default=0.0))
        divergence = "UNKNOWN"
        if iv > 0:
            divergence = "DIVERGENCE" if abs(iv - vix) >= self.iv_vix_divergence_threshold else "ALIGNED"
        pressure = 0.0
        explanation = ["India VIX is used for sizing/risk-governance context only, not direct entry approval."]
        if reliability < self.min_source_reliability:
            pressure += 18; explanation.append("India VIX source reliability is below configured threshold.")
        if regime == "EXTREME_VOL":
            pressure += 46; explanation.append("Extreme VIX regime requires strong risk reduction.")
        elif regime == "HIGH_VOL":
            pressure += 24; explanation.append("High VIX regime reduces aggressive entries and short-premium risk appetite.")
        elif regime == "LOW_VOL":
            pressure += 8; explanation.append("Low VIX regime can reduce premium buying edge unless breakout readiness confirms.")
        if spike == "VIX_SPIKE":
            pressure += 28; explanation.append("VIX spike detected; volatility risk is expanding.")
        if cooldown == "VIX_COOLDOWN":
            pressure += 8; explanation.append("VIX cooldown detected; check IV crush / premium decay risk.")
        if divergence == "DIVERGENCE":
            pressure += 14; explanation.append("IV-vs-VIX divergence detected; option premium context requires caution.")
        impact = "BLOCK" if pressure >= 78 else "WAIT" if pressure >= 50 else "REDUCE" if pressure >= 22 else "NEUTRAL"
        return VIXRegimeResult(
            india_vix_status="PUBLISHED",
            india_vix_value=round(vix, 2),
            vix_regime=regime,
            vix_spike_status=spike,
            vix_cooldown_status=cooldown,
            vix_source_reliability=round(reliability, 2),
            iv_vs_vix_divergence=divergence,
            vix_decision_impact=impact,
            vix_explanation=explanation,
            data_quality="OK" if reliability >= self.min_source_reliability else "PARTIAL",
        )
