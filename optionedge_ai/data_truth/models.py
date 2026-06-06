from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class DataTruthCheck:
    name: str
    approved: bool
    status: str
    severity: str
    score: float
    reason: str
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LegTruthSnapshot:
    label: str
    instrument: str
    tradingsymbol: str
    exchange: str
    instrument_token: Optional[int]
    expiry: str
    strike: float
    option_type: str
    transaction: str
    quantity: int
    lot_size: Optional[int]
    row_found: bool = False
    ltp: float = 0.0
    bid: float = 0.0
    ask: float = 0.0
    mid: float = 0.0
    bid_qty: int = 0
    ask_qty: int = 0
    depth_available: int = 0
    quote_timestamp: Optional[str] = None
    quote_age_seconds: Optional[float] = None
    broker_ltp: float = 0.0
    websocket_ltp: float = 0.0
    broker_websocket_match_pct: Optional[float] = None
    quality_score: float = 0.0
    status: str = "UNKNOWN"
    reasons: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class DataTruthResult:
    timestamp: str
    approved: bool
    status: str
    severity: str
    data_truth_score: float
    reliability: str
    action: str
    reason: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    checks: List[DataTruthCheck] = field(default_factory=list)
    legs: List[LegTruthSnapshot] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["checks"] = [c.to_dict() if hasattr(c, "to_dict") else c for c in self.checks]
        d["legs"] = [l.to_dict() if hasattr(l, "to_dict") else l for l in self.legs]
        return d

    @classmethod
    def approved_result(cls, score: float = 100.0, reason: str = "Data truth approved", **diagnostics: Any) -> "DataTruthResult":
        return cls(
            timestamp=datetime.now().isoformat(),
            approved=True,
            status="APPROVED",
            severity="INFO",
            data_truth_score=round(float(score), 2),
            reliability="SAFE" if score >= 85 else "DEGRADED",
            action="ALLOW",
            reason=reason,
            reasons=[reason],
            warnings=[],
            checks=[],
            legs=[],
            diagnostics=diagnostics,
        )

    @classmethod
    def blocked(cls, reasons: List[str], score: float = 0.0, warnings: Optional[List[str]] = None, **diagnostics: Any) -> "DataTruthResult":
        reasons = [str(r) for r in reasons if r] or ["DATA_TRUTH_BLOCKED"]
        return cls(
            timestamp=datetime.now().isoformat(),
            approved=False,
            status="BLOCKED",
            severity="BLOCK",
            data_truth_score=round(float(score), 2),
            reliability="BLOCKED",
            action="NO_TRADE",
            reason=reasons[0],
            reasons=reasons,
            warnings=warnings or [],
            checks=[],
            legs=[],
            diagnostics=diagnostics,
        )
