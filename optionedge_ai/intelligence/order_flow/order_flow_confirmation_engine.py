from __future__ import annotations
from dataclasses import asdict, dataclass, field
from typing import Any
from .volume_confirmation_engine import VolumeConfirmationEngine
from .volume_dryup_detector import VolumeDryupDetector
from .absorption_proxy_engine import AbsorptionProxyEngine
from .aggressive_flow_proxy_engine import AggressiveFlowProxyEngine
from .delta_proxy_divergence_engine import DeltaProxyDivergenceEngine
from .volume_climax_detector import VolumeClimaxDetector

@dataclass
class OrderFlowConfirmationResult:
    volume_expansion_status: str
    volume_dryup_status: str
    absorption_status: str
    aggressive_flow_proxy: str
    delta_proxy_divergence: str
    volume_climax_status: str
    low_volume_breakout_warning: str
    order_flow_proxy_confidence: float
    order_flow_data_quality: str
    order_flow_decision_impact: str
    explanation: list[str] = field(default_factory=list)
    components: dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> dict[str, Any]: return asdict(self)

class OrderFlowConfirmationEngine:
    """P1 order-flow confirmation composite. All outputs are data-quality aware proxies."""
    def __init__(self, *, volume_expansion_mult: float = 1.5, volume_dryup_mult: float = 0.65, absorption_volume_mult: float = 1.6, climax_volume_mult: float = 2.6, min_proxy_confidence: float = 50.0, low_volume_breakout_penalty: float = 16.0) -> None:
        self.volume = VolumeConfirmationEngine(volume_expansion_mult, low_volume_breakout_penalty)
        self.dryup = VolumeDryupDetector(volume_dryup_mult)
        self.absorption = AbsorptionProxyEngine(absorption_volume_mult)
        self.aggressive = AggressiveFlowProxyEngine()
        self.delta = DeltaProxyDivergenceEngine()
        self.climax = VolumeClimaxDetector(climax_volume_mult)
        self.min_proxy_confidence = min_proxy_confidence
    def evaluate(self, candles: list[dict[str, Any]] | None = None, option_rows: list[dict[str, Any]] | None = None) -> OrderFlowConfirmationResult:
        candles = candles or []
        option_rows = option_rows or []
        vol = self.volume.evaluate(candles)
        dry = self.dryup.evaluate(candles)
        absr = self.absorption.evaluate(candles)
        agr = self.aggressive.evaluate(candles, option_rows)
        div = self.delta.evaluate(candles, option_rows)
        clim = self.climax.evaluate(candles)
        components = {"volume": vol.to_dict(), "dryup": dry.to_dict(), "absorption": absr.to_dict(), "aggressive": agr.to_dict(), "delta": div.to_dict(), "climax": clim.to_dict()}
        explanation = vol.explanation + dry.explanation + absr.explanation + agr.explanation + div.explanation + clim.explanation
        quality_values = [vol.data_quality, dry.data_quality, absr.data_quality, agr.data_quality, div.data_quality, clim.data_quality]
        okish = sum(q in {"OK", "PROXY"} for q in quality_values)
        if okish == 0:
            quality = "INSUFFICIENT"
        elif okish < 3:
            quality = "PROXY_INSUFFICIENT"
        else:
            quality = "PROXY"
        confidence = max(vol.confidence, absr.confidence, agr.confidence, div.confidence, 55.0 if clim.volume_climax_status != "NO_VOLUME_CLIMAX" else 0.0)
        low_vol = "YES" if vol.volume_expansion_status == "LOW_VOLUME_BREAKOUT_WARNING" else "NO"
        impacts = " ".join([vol.decision_impact, dry.decision_impact, absr.decision_impact, agr.decision_impact, div.decision_impact, clim.decision_impact]).upper()
        if "EXIT_ESCALATE" in impacts or "REDUCE" in impacts:
            impact = "REDUCE_OR_EXIT_ESCALATE"
        elif "BOOST_BULLISH" in impacts and "BOOST_BEARISH" not in impacts:
            impact = "BOOST_BULLISH"
        elif "BOOST_BEARISH" in impacts and "BOOST_BULLISH" not in impacts:
            impact = "BOOST_BEARISH"
        elif "BOOST" in impacts:
            impact = "MIXED_FLOW"
        else:
            impact = "NEUTRAL"
        return OrderFlowConfirmationResult(vol.volume_expansion_status, dry.volume_dryup_status, absr.absorption_status, agr.aggressive_flow_proxy, div.delta_proxy_divergence, clim.volume_climax_status, low_vol, round(confidence,2), quality, impact, explanation, components)
