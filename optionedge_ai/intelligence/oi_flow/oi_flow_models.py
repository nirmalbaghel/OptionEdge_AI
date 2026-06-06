from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class OIFlowConfig:
    min_snapshots: int = 2
    near_atm_strikes: int = 3
    min_oi_change_pct: float = 3.0
    strong_oi_change_pct: float = 8.0
    min_volume: float = 1.0
    stale_max_age_seconds: float = 120.0
    wide_spread_pct: float = 5.0
    conflict_score_threshold: float = 18.0


@dataclass
class OIFlowResult:
    symbol: str
    status: str
    oi_data_quality: str
    buildup_state: str
    options_flow_state: str
    call_writing_strength: float
    put_writing_strength: float
    call_unwinding_status: str
    put_unwinding_status: str
    call_short_covering: str
    put_short_covering: str
    oi_wall_shift: str
    covering_only_warning: str
    expiry_adjustment_risk: str
    oi_signal_conflict: str
    writer_aggression_score: float
    bullish_score: float
    bearish_score: float
    confidence: float
    decision_impact: str
    state_rows: list[dict[str, Any]] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)
    no_lookahead_source_time: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)
