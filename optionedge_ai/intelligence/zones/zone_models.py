from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class ZoneConfig:
    displacement_body_ratio: float = 0.55
    displacement_range_atr_mult: float = 1.15
    base_max_candles: int = 3
    min_zone_strength: float = 35.0
    freshness_decay_per_retest: float = 12.0
    max_retests_for_fresh: int = 2
    min_rr_to_opposite_zone: float = 1.15
    near_zone_pct: float = 0.0018
    stale_max_age_candles: int = 120
    timeframes: tuple[str, ...] = ("30m", "15m", "5m", "3m", "1m")
    max_base_candles: int = 3
    flip_confirmation_candles: int = 2


@dataclass
class SupplyDemandZone:
    zone_id: str
    symbol: str
    timeframe: str
    zone_type: str  # DEMAND | SUPPLY
    origin_time: str
    source_time: str
    upper: float
    lower: float
    midpoint: float
    strength: float
    freshness: str
    retest_count: int
    flip_status: str
    validity_status: str
    invalidation: float
    target: float | None
    rr_to_opposite_zone: float | None
    decision_impact: str
    zone_state: str = "UNKNOWN"
    zone_reaction: str = "UNKNOWN"
    poor_rr_warning: str = ""
    entry_quality_impact: str = "NEUTRAL"
    target_quality_impact: str = "UNKNOWN"
    stop_invalidation_reference: float | None = None
    scoring_breakdown: dict[str, Any] = field(default_factory=dict)
    evidence: list[str] = field(default_factory=list)
    no_lookahead_source_time: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class ZoneIntelligenceResult:
    symbol: str
    status: str
    data_quality: str
    nearest_demand_zone: dict[str, Any] | None
    nearest_supply_zone: dict[str, Any] | None
    price_location: str
    zone_state: str
    zone_strength: float
    zone_freshness: str
    retest_count: int
    zone_flip_status: str
    zone_target: float | None
    zone_invalidation: float | None
    zone_rr: float | None
    zone_decision_impact: str
    zones: list[dict[str, Any]]
    warnings: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    no_lookahead_source_time: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
