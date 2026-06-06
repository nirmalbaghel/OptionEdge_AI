from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get

@dataclass
class DeltaProxyDivergenceResult:
    delta_proxy_divergence: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class DeltaProxyDivergenceEngine:
    def evaluate(self, candles: list[dict[str, Any]] | None = None, option_rows: list[dict[str, Any]] | None = None) -> DeltaProxyDivergenceResult:
        candles = candles or []
        option_rows = option_rows or []
        if len(candles) < 2:
            return DeltaProxyDivergenceResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need candle changes for delta proxy divergence"])
        price_delta = sf(get(candles[-1], "close")) - sf(get(candles[-2], "close"))
        ce_delta = sum(sf(get(r, "ltp_delta", "price_delta")) for r in option_rows[-20:] if str(get(r, "option_type", "type", default="")).upper() == "CE")
        pe_delta = sum(sf(get(r, "ltp_delta", "price_delta")) for r in option_rows[-20:] if str(get(r, "option_type", "type", default="")).upper() == "PE")
        if not option_rows or (ce_delta == 0 and pe_delta == 0):
            return DeltaProxyDivergenceResult("NO_DELTA_PROXY_INPUT", 30.0, "PROXY_INSUFFICIENT", "NEUTRAL", ["Option premium deltas unavailable; no delta divergence fabricated"])
        if price_delta > 0 and ce_delta <= 0:
            return DeltaProxyDivergenceResult("BULLISH_PRICE_WEAK_DELTA_DIVERGENCE", 62.0, "PROXY", "REDUCE_BULLISH", ["Index rose but CE premium proxy did not confirm"])
        if price_delta < 0 and pe_delta <= 0:
            return DeltaProxyDivergenceResult("BEARISH_PRICE_WEAK_DELTA_DIVERGENCE", 62.0, "PROXY", "REDUCE_BEARISH", ["Index fell but PE premium proxy did not confirm"])
        return DeltaProxyDivergenceResult("NO_DIVERGENCE", 58.0, "PROXY", "NEUTRAL", ["Price and option premium proxy are not diverging"])
