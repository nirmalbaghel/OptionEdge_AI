from __future__ import annotations
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Protocol


@dataclass
class IndicatorSignal:
    name: str
    instrument: str
    timeframe: str
    direction: str
    value: float = 0.0
    score: float = 0.0
    confidence: float = 0.0
    weight: float = 1.0
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class Indicator(Protocol):
    name: str
    def compute(self, instrument: str, timeframe: str, candles: Iterable[Any], **context: Any) -> IndicatorSignal: ...

# Backward-compatible aliases used by early v11.9 scaffolding
IndicatorResult = IndicatorSignal
IndicatorInput = dict
IndicatorContract = Indicator
