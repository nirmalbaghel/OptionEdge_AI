from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get, avg, rng, close_location

@dataclass
class AggressiveFlowProxyResult:
    aggressive_flow_proxy: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class AggressiveFlowProxyEngine:
    def evaluate(self, candles: list[dict[str, Any]] | None = None, option_rows: list[dict[str, Any]] | None = None) -> AggressiveFlowProxyResult:
        candles = candles or []
        if len(candles) < 4:
            return AggressiveFlowProxyResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need candles for aggressive flow proxy; true tape unavailable"])
        latest = candles[-1]
        base_range = avg([rng(c) for c in candles[:-1][-10:]])
        vol_base = avg([sf(get(c, "volume", "vol")) for c in candles[:-1][-10:]])
        vol = sf(get(latest, "volume", "vol"))
        cl = close_location(latest)
        if base_range <= 0 or vol_base <= 0:
            return AggressiveFlowProxyResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["OHLCV baseline missing; no aggressive flow proxy fabricated"])
        strong_candle = rng(latest) >= base_range and vol >= vol_base * 1.25
        if strong_candle and cl >= 0.72:
            return AggressiveFlowProxyResult("AGGRESSIVE_BUYING_PROXY", 66.0, "PROXY", "BOOST_BULLISH", ["Strong close + range expansion + volume expansion; true tape unavailable so marked proxy"])
        if strong_candle and cl <= 0.28:
            return AggressiveFlowProxyResult("AGGRESSIVE_SELLING_PROXY", 66.0, "PROXY", "BOOST_BEARISH", ["Weak close + range expansion + volume expansion; true tape unavailable so marked proxy"])
        return AggressiveFlowProxyResult("NO_AGGRESSIVE_FLOW_PROXY", 42.0, "PROXY", "NEUTRAL", ["No aggressive candle-flow proxy; true bid/ask tape unavailable"])
