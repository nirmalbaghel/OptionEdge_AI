from __future__ import annotations

from typing import Any

from .oi_flow_models import OIFlowConfig


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


class CallPutWritingClassifier:
    """Strike-aware CE/PE writing, unwinding and short-covering classifier."""

    def __init__(self, config: OIFlowConfig | None = None) -> None:
        self.config = config or OIFlowConfig()

    def classify(self, state_rows: list[dict[str, Any]], *, underlying_delta: float = 0.0) -> dict[str, Any]:
        ce = [r for r in state_rows if r.get("option_type") == "CE"]
        pe = [r for r in state_rows if r.get("option_type") == "PE"]
        ce_oi = sum(_sf(r.get("oi_delta")) for r in ce)
        pe_oi = sum(_sf(r.get("oi_delta")) for r in pe)
        ce_ltp = sum(_sf(r.get("ltp_delta")) for r in ce)
        pe_ltp = sum(_sf(r.get("ltp_delta")) for r in pe)
        ce_vol = sum(_sf(r.get("volume")) for r in ce)
        pe_vol = sum(_sf(r.get("volume")) for r in pe)
        ce_iv = sum(_sf(r.get("iv_delta")) for r in ce)
        pe_iv = sum(_sf(r.get("iv_delta")) for r in pe)
        return {
            "call_writing_strength": self._writing_strength(ce_oi, -ce_ltp, ce_vol, ce_iv),
            "put_writing_strength": self._writing_strength(pe_oi, -pe_ltp, pe_vol, pe_iv),
            "call_unwinding_status": "ACTIVE" if ce_oi < 0 and ce_ltp <= 0 else "NONE",
            "put_unwinding_status": "ACTIVE" if pe_oi < 0 and pe_ltp <= 0 else "NONE",
            "call_short_covering": "ACTIVE" if ce_oi < 0 and ce_ltp > 0 and underlying_delta > 0 and ce_vol >= self.config.min_volume else "NONE",
            "put_short_covering": "ACTIVE" if pe_oi < 0 and pe_ltp > 0 and underlying_delta < 0 and pe_vol >= self.config.min_volume else "NONE",
            "side_diagnostics": {
                "ce_oi_delta": round(ce_oi, 2), "pe_oi_delta": round(pe_oi, 2),
                "ce_ltp_delta": round(ce_ltp, 2), "pe_ltp_delta": round(pe_ltp, 2),
                "ce_volume": round(ce_vol, 2), "pe_volume": round(pe_vol, 2),
            },
        }

    def _writing_strength(self, oi_delta: float, premium_decay_or_pressure: float, volume: float, iv_delta: float) -> float:
        if oi_delta <= 0:
            return 0.0
        score = min(52.0, oi_delta / 20.0)
        if premium_decay_or_pressure > 0:
            score += min(18.0, premium_decay_or_pressure * 4.0)
        if volume >= self.config.min_volume:
            score += min(22.0, volume ** 0.5)
        if iv_delta >= 0:
            score += min(8.0, iv_delta * 10.0)
        return round(max(0.0, min(100.0, score)), 2)
