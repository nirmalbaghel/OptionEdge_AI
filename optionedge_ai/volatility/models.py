from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class VolatilityPoint:
    instrument: str
    expiry: str
    strike: float
    option_type: str
    ltp: float
    bid: float = 0.0
    ask: float = 0.0
    mid: float = 0.0
    oi: float = 0.0
    volume: float = 0.0
    iv: Optional[float] = None
    delta: Optional[float] = None
    gamma: Optional[float] = None
    theta: Optional[float] = None
    vega: Optional[float] = None
    moneyness_pct: float = 0.0
    spread_pct: Optional[float] = None
    quality_score: float = 0.0
    source: str = "CHAIN"
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ExpiryVolSurface:
    instrument: str
    expiry: str
    spot: float
    forward: float
    dte_days: float
    atm_strike: Optional[float]
    atm_iv: Optional[float]
    atm_iv_source: str = "UNKNOWN"
    put_skew_5pct: Optional[float] = None
    call_skew_5pct: Optional[float] = None
    rr_25_delta: Optional[float] = None
    butterfly_25_delta: Optional[float] = None
    skew_slope: Optional[float] = None
    wing_richness: Optional[float] = None
    expected_move_1sigma: Optional[float] = None
    expected_move_low: Optional[float] = None
    expected_move_high: Optional[float] = None
    quality_score: float = 0.0
    points_used: int = 0
    liquid_points: int = 0
    warnings: List[str] = field(default_factory=list)
    surface_points: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SkewSnapshot:
    instrument: str
    expiry: str
    spot: float
    atm_iv: float
    put_skew: float
    call_skew: float
    skew_score: float
    skew_state: str
    steepening_signal: str
    recommendation: str
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TermStructureSnapshot:
    instrument: str
    front_expiry: str
    next_expiry: str
    front_atm_iv: float
    next_atm_iv: float
    term_spread: float
    term_state: str
    event_risk_flag: bool
    recommendation: str
    expiries: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class IVRankPercentileSnapshot:
    instrument: str
    current_iv: float
    lookback_count: int
    iv_rank: float
    iv_percentile: float
    min_iv: float
    max_iv: float
    median_iv: float
    status: str
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class RealizedImpliedSnapshot:
    instrument: str
    realized_vol: float
    implied_vol: float
    spread: float
    spread_pct_of_rv: float
    state: str
    recommendation: str
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class VolatilityIntelligenceSnapshot:
    timestamp: str
    instrument: str
    spot: float
    approved: bool
    status: str
    severity: str
    vol_risk: str
    vol_regime: str
    volatility_score: float
    atm_iv: float
    iv_rank: float
    iv_percentile: float
    realized_vol: float
    implied_realized_spread: float
    expected_move_pct: float
    expected_move_low: float
    expected_move_high: float
    put_skew: float
    call_skew: float
    term_structure_state: str
    vol_crush_probability: float
    surface_anomaly_score: float
    strategy_recommendation: str
    primary_reason: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    surfaces: List[Dict[str, Any]] = field(default_factory=list)
    skew: Dict[str, Any] = field(default_factory=dict)
    term_structure: Dict[str, Any] = field(default_factory=dict)
    iv_rank_detail: Dict[str, Any] = field(default_factory=dict)
    realized_implied: Dict[str, Any] = field(default_factory=dict)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def blocked(cls, instrument: str, spot: float, reason: str, warnings: Optional[List[str]] = None) -> "VolatilityIntelligenceSnapshot":
        return cls(
            timestamp=datetime.now().isoformat(), instrument=instrument, spot=float(spot or 0.0), approved=False,
            status="BLOCKED", severity="BLOCK", vol_risk="UNKNOWN", vol_regime="UNKNOWN", volatility_score=0.0,
            atm_iv=0.0, iv_rank=0.0, iv_percentile=0.0, realized_vol=0.0, implied_realized_spread=0.0,
            expected_move_pct=0.0, expected_move_low=0.0, expected_move_high=0.0, put_skew=0.0, call_skew=0.0,
            term_structure_state="UNKNOWN", vol_crush_probability=0.0, surface_anomaly_score=100.0,
            strategy_recommendation="NO_TRADE_DATA_INSUFFICIENT", primary_reason=reason, reasons=[reason], warnings=warnings or [],
            diagnostics={"blocked_reason": reason},
        )
