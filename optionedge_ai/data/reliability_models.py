from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

@dataclass(frozen=True)
class CandleRecord:
    timestamp: str
    instrument: str
    timeframe: str
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0
    source: str = "LIVE"
    quality: str = "OK"
    def to_dict(self)->Dict[str,Any]: return asdict(self)

@dataclass(frozen=True)
class OptionPremiumRecord:
    timestamp: str
    instrument: str
    tradingsymbol: str
    strike: float
    option_type: str
    open: float
    high: float
    low: float
    close: float
    bid: float = 0.0
    ask: float = 0.0
    oi: float = 0.0
    iv: float = 0.0
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    quality: str = "OK"
    def to_dict(self)->Dict[str,Any]: return asdict(self)

@dataclass
class DataQualityEvent:
    timestamp: str
    instrument: str
    category: str
    severity: str
    message: str
    expected: Any = None
    actual: Any = None
    action: str = "MONITOR"
    metadata: Dict[str,Any] = field(default_factory=dict)
    def to_dict(self)->Dict[str,Any]: return asdict(self)

@dataclass
class DataReliabilitySnapshot:
    timestamp: str
    instrument: str
    health_score: int
    missing_candles: int = 0
    stale_ticks: int = 0
    duplicate_ticks: int = 0
    websocket_disconnects: int = 0
    broker_desync_events: int = 0
    api_failures: int = 0
    latest_action: str = "OK"
    warnings: List[str] = field(default_factory=list)
    def to_dict(self)->Dict[str,Any]: return asdict(self)
