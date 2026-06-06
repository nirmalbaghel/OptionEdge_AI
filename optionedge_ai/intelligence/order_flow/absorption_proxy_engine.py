from __future__ import annotations
from dataclasses import asdict, dataclass
from typing import Any
from ._utils import sf, get, avg, rng, body, close_location

@dataclass
class AbsorptionProxyResult:
    absorption_status: str
    confidence: float
    data_quality: str
    decision_impact: str
    explanation: list[str]
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class AbsorptionProxyEngine:
    def __init__(self, absorption_volume_mult: float = 1.6) -> None: self.absorption_volume_mult = absorption_volume_mult
    def evaluate(self, candles: list[dict[str, Any]] | None = None) -> AbsorptionProxyResult:
        candles = candles or []
        if len(candles) < 5:
            return AbsorptionProxyResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["Need at least 5 candles for absorption proxy"])
        latest = candles[-1]
        base_vol = avg([sf(get(c, "volume", "vol")) for c in candles[:-1][-20:]])
        vol = sf(get(latest, "volume", "vol"))
        r = rng(latest); b = body(latest); cl = close_location(latest)
        if base_vol <= 0 or vol <= 0 or r <= 0:
            return AbsorptionProxyResult("INSUFFICIENT_DATA", 0.0, "INSUFFICIENT", "NEUTRAL", ["OHLCV incomplete; no absorption proxy fabricated"])
        high_vol = vol >= base_vol * self.absorption_volume_mult
        small_body = b <= r * 0.35
        if high_vol and small_body and cl < 0.35:
            return AbsorptionProxyResult("SUPPLY_ABSORPTION_OR_SELLING_PRESSURE", 70.0, "PROXY", "REDUCE_BULLISH", ["High volume with small body and weak close suggests supply absorption/selling pressure proxy"])
        if high_vol and small_body and cl > 0.65:
            return AbsorptionProxyResult("DEMAND_ABSORPTION_OR_BUYING_PRESSURE", 70.0, "PROXY", "REDUCE_BEARISH", ["High volume with small body and strong close suggests demand absorption/buying pressure proxy"])
        return AbsorptionProxyResult("NO_ABSORPTION_PROXY", 45.0, "PROXY", "NEUTRAL", ["No strong candle-spread/volume absorption proxy"])
