from __future__ import annotations

from dataclasses import dataclass, field, asdict
from enum import Enum
from typing import Any, Dict, List, Optional

from optionedge_ai.common.numerics import clamp, safe_float


class ScanDirection(str, Enum):
    BULLISH = "BULLISH"
    BEARISH = "BEARISH"
    NEUTRAL = "NEUTRAL"
    CONFLICT = "CONFLICT"


class ScanSignalType(str, Enum):
    TREND_STRENGTH = "TREND_STRENGTH"
    BREAKOUT = "BREAKOUT"
    BREAKDOWN = "BREAKDOWN"
    RETEST = "RETEST"
    FAKE_BREAKOUT = "FAKE_BREAKOUT"
    VOLUME_SPIKE = "VOLUME_SPIKE"
    GAP_CONTINUATION = "GAP_CONTINUATION"
    GAP_FADE = "GAP_FADE"
    ORB = "OPENING_RANGE_BREAKOUT"
    CPR_PIVOT = "CPR_PIVOT"
    MTF_ALIGNMENT = "MTF_ALIGNMENT"


@dataclass(frozen=True)
class Candle:
    timestamp: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    open_interest: float = 0.0

    @classmethod
    def from_any(cls, row: Any) -> "Candle":
        if isinstance(row, cls):
            return row
        if not isinstance(row, dict):
            raise TypeError("Candle row must be dict-like")
        return cls(
            timestamp=str(row.get("timestamp") or row.get("time") or row.get("date") or ""),
            open=safe_float(row.get("open") or row.get("o")),
            high=safe_float(row.get("high") or row.get("h")),
            low=safe_float(row.get("low") or row.get("l")),
            close=safe_float(row.get("close") or row.get("c") or row.get("ltp")),
            volume=safe_float(row.get("volume") or row.get("v")),
            open_interest=safe_float(row.get("oi") or row.get("open_interest")),
        )

    @property
    def body(self) -> float:
        return abs(self.close - self.open)

    @property
    def range(self) -> float:
        return max(0.0, self.high - self.low)

    @property
    def direction(self) -> ScanDirection:
        if self.close > self.open:
            return ScanDirection.BULLISH
        if self.close < self.open:
            return ScanDirection.BEARISH
        return ScanDirection.NEUTRAL


@dataclass
class ScanSignal:
    signal_type: str
    instrument: str
    timeframe: str
    direction: str
    confidence: float
    score: float
    severity: str = "INFO"
    price_level: Optional[float] = None
    invalidation_level: Optional[float] = None
    reasons: List[str] = field(default_factory=list)
    evidence: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.confidence = round(clamp(self.confidence), 3)
        self.score = round(clamp(self.score, -100.0, 100.0), 3)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScanSnapshot:
    instrument: str
    mode: str = "PAPER"
    signals: List[ScanSignal] = field(default_factory=list)
    final_direction: str = "NEUTRAL"
    confidence: float = 0.0
    opportunity_score: float = 0.0
    risk_flags: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def add(self, signal: Optional[ScanSignal]) -> None:
        if signal is not None:
            self.signals.append(signal)

    def finalize(self) -> "ScanSnapshot":
        bull = sum(s.score * (s.confidence / 100.0) for s in self.signals if s.direction == "BULLISH")
        bear = sum(abs(s.score) * (s.confidence / 100.0) for s in self.signals if s.direction == "BEARISH")
        total = bull + bear
        if total <= 0:
            self.final_direction = "NEUTRAL"
            self.confidence = 0.0
            self.opportunity_score = 0.0
            return self
        edge = bull - bear
        self.final_direction = "BULLISH" if edge > 8 else "BEARISH" if edge < -8 else "NEUTRAL"
        self.confidence = round(clamp(abs(edge) / max(total, 1.0) * 100.0), 2)
        self.opportunity_score = round(clamp(total / max(len(self.signals), 1)), 2)
        if self.confidence < 35:
            self.risk_flags.append("LOW_SCANNER_CONVICTION")
        if bull > 0 and bear > 0 and min(bull, bear) / max(bull, bear) > 0.55:
            self.final_direction = "CONFLICT"
            self.risk_flags.append("SCANNER_DIRECTION_CONFLICT")
        return self

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["signals"] = [s.to_dict() for s in self.signals]
        return d
