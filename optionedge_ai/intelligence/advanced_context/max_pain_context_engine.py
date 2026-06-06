from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import clamp, first, pct_distance, sf, upper


@dataclass
class MaxPainContextResult:
    max_pain_status: str = "UNPUBLISHED"
    max_pain_value: float | None = None
    distance_from_max_pain: float | None = None
    max_pain_reliability: float = 0.0
    writer_defense_zone: str = "UNKNOWN"
    expiry_magnet_warning: str = "NO"
    max_pain_drift: str = "UNKNOWN"
    max_pain_decision_impact: str = "NEUTRAL"
    max_pain_explanation: list[str] = field(default_factory=list)
    data_quality: str = "INSUFFICIENT"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class MaxPainContextEngine:
    """Max-pain context validator.

    Uses only already-published max-pain truth. It never calculates/fabricates max pain
    from an incomplete chain and never treats max pain as a direct entry target.
    """

    def __init__(
        self,
        *,
        use_only_if_published: bool = True,
        max_distance_pct_for_magnet: float = 0.35,
        min_reliability_score: float = 60.0,
        expiry_magnet_wait_threshold: float = 55.0,
        expiry_magnet_block_threshold: float = 78.0,
    ) -> None:
        self.use_only_if_published = bool(use_only_if_published)
        self.max_distance_pct_for_magnet = float(max_distance_pct_for_magnet)
        self.min_reliability_score = float(min_reliability_score)
        self.expiry_magnet_wait_threshold = float(expiry_magnet_wait_threshold)
        self.expiry_magnet_block_threshold = float(expiry_magnet_block_threshold)

    def evaluate(self, *, max_pain_context: dict[str, Any] | None = None, spot: float = 0.0) -> MaxPainContextResult:
        ctx = max_pain_context or {}
        value = sf(first(ctx, names=("max_pain_value", "max_pain", "max_pain_level", "published_max_pain"), default=0.0))
        source_status = upper(first(ctx, names=("max_pain_status", "max_pain_source_status", "source_status", "status"), default=""), "")
        published = source_status in {"PUBLISHED", "TRUSTED", "VERIFIED", "OK"} or bool(first(ctx, names=("max_pain_published", "published"), default=False))
        if value <= 0 or (self.use_only_if_published and not published):
            return MaxPainContextResult(
                max_pain_status="UNPUBLISHED",
                max_pain_explanation=["Max-pain value is not published by trusted data truth; no expiry magnet value is fabricated."],
            )
        reliability_raw = first(ctx, names=("max_pain_reliability", "reliability", "source_reliability", "trust_score"), default=None)
        reliability = clamp(sf(reliability_raw, 50.0 if reliability_raw is None else 0.0))
        dist = pct_distance(sf(spot), value) if spot else None
        drift_value = sf(first(ctx, names=("max_pain_drift", "max_pain_drift_points", "drift_points"), default=0.0))
        prev = sf(first(ctx, names=("previous_max_pain", "prev_max_pain"), default=0.0))
        if not drift_value and prev > 0:
            drift_value = value - prev
        drift = "UP" if drift_value > 0 else "DOWN" if drift_value < 0 else "FLAT_OR_UNKNOWN"
        near = dist is not None and dist <= self.max_distance_pct_for_magnet
        writer_defense = "ACTIVE" if near and reliability >= self.min_reliability_score else "LOW_RELIABILITY" if near else "NOT_NEAR"
        pressure = 0.0
        explanation: list[str] = ["Max pain is used only as expiry context, never as direct entry approval."]
        if reliability < self.min_reliability_score:
            pressure += 20
            explanation.append("Published max-pain reliability is below configured threshold.")
        if near and reliability >= self.min_reliability_score:
            pressure += 58
            explanation.append("Spot is near reliable max-pain; expiry magnet/writer-defense context is active.")
        if abs(drift_value) > 0:
            pressure += 8
            explanation.append(f"Max-pain drift is {drift}.")
        if pressure >= self.expiry_magnet_block_threshold:
            impact = "BLOCK"
        elif pressure >= self.expiry_magnet_wait_threshold:
            impact = "WAIT"
        elif reliability < self.min_reliability_score:
            impact = "REDUCE"
        else:
            impact = "NEUTRAL"
        return MaxPainContextResult(
            max_pain_status="PUBLISHED",
            max_pain_value=round(value, 2),
            distance_from_max_pain=round(dist, 4) if dist is not None else None,
            max_pain_reliability=round(reliability, 2),
            writer_defense_zone=writer_defense,
            expiry_magnet_warning="YES" if near and reliability >= self.min_reliability_score else "NO",
            max_pain_drift=drift,
            max_pain_decision_impact=impact,
            max_pain_explanation=explanation,
            data_quality="OK" if reliability >= self.min_reliability_score else "PARTIAL",
        )
