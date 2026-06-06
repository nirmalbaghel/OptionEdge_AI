from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import clamp, first, sf, upper


@dataclass
class VolatilityCompressionResult:
    realized_volatility_state: str = "INSUFFICIENT_DATA"
    iv_compression_status: str = "UNKNOWN"
    volatility_compression_score: float = 0.0
    breakout_readiness: str = "UNKNOWN"
    volatility_expansion_status: str = "UNKNOWN"
    fake_breakout_volatility_risk: str = "UNKNOWN"
    volatility_decision_impact: str = "NEUTRAL"
    volatility_explanation: list[str] = field(default_factory=list)
    data_quality: str = "INSUFFICIENT"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class VolatilityCompressionEngine:
    """Realized/IV compression and expansion context from bounded published inputs."""

    def __init__(
        self,
        *,
        realized_compression_threshold: float = 0.45,
        iv_compression_threshold: float = 25.0,
        expansion_threshold: float = 1.8,
        breakout_readiness_threshold: float = 58.0,
        fake_breakout_risk_threshold: float = 58.0,
    ) -> None:
        self.realized_compression_threshold = float(realized_compression_threshold)
        self.iv_compression_threshold = float(iv_compression_threshold)
        self.expansion_threshold = float(expansion_threshold)
        self.breakout_readiness_threshold = float(breakout_readiness_threshold)
        self.fake_breakout_risk_threshold = float(fake_breakout_risk_threshold)

    def evaluate(
        self,
        *,
        candles: list[dict[str, Any]] | None = None,
        iv_context: dict[str, Any] | None = None,
        order_flow: dict[str, Any] | None = None,
        trap: dict[str, Any] | None = None,
        premium_risk: dict[str, Any] | None = None,
    ) -> VolatilityCompressionResult:
        rows = list(candles or [])[-40:]
        if len(rows) < 5:
            return VolatilityCompressionResult(volatility_explanation=["Not enough candle rows to classify realized volatility compression/expansion."])
        ranges: list[float] = []
        for r in rows:
            close = sf(first(r, names=("close", "ltp", "price"), default=0.0))
            high = sf(first(r, names=("high",), default=0.0))
            low = sf(first(r, names=("low",), default=0.0))
            if close > 0 and high > 0 and low > 0:
                ranges.append(max(high - low, 0.0) / close * 100.0)
        if len(ranges) < 5:
            return VolatilityCompressionResult(volatility_explanation=["Candle rows do not contain enough OHLC truth for volatility classification."])
        recent = sum(ranges[-5:]) / 5.0
        older = sum(ranges[:-5]) / max(len(ranges[:-5]), 1)
        last = ranges[-1]
        realized_state = "COMPRESSED" if recent <= self.realized_compression_threshold or (older > 0 and recent <= older * 0.65) else "EXPANDING" if older > 0 and last >= older * self.expansion_threshold else "NORMAL"
        iv_ctx = iv_context or {}
        iv_pct = sf(first(iv_ctx, names=("iv_percentile", "iv_rank", "iv_percent", "atm_iv_percentile"), default=0.0))
        iv_change = sf(first(iv_ctx, names=("iv_change_pct", "iv_delta_pct", "iv_change"), default=0.0))
        iv_status = "UNKNOWN"
        if iv_pct > 0 or iv_change != 0:
            iv_status = "IV_COMPRESSION" if (iv_pct > 0 and iv_pct <= self.iv_compression_threshold) or iv_change <= -5 else "IV_EXPANSION" if iv_change >= 8 else "NORMAL"
        compression_score = 0.0
        explanation: list[str] = []
        if realized_state == "COMPRESSED":
            compression_score += 42; explanation.append("Realized volatility is compressed versus configured/recent range threshold.")
        if iv_status == "IV_COMPRESSION":
            compression_score += 30; explanation.append("IV compression is present from published IV truth.")
        of = order_flow or {}
        tr = trap or {}
        pr = premium_risk or {}
        order_ok = upper(of.get("order_flow_decision_impact"), "NEUTRAL") in {"BOOST", "NEUTRAL"} and upper(of.get("low_volume_breakout_warning"), "NO") != "YES"
        breakout = "READY" if compression_score >= self.breakout_readiness_threshold and order_ok else "NOT_READY" if compression_score >= self.breakout_readiness_threshold else "UNKNOWN"
        expansion = "VOLATILITY_EXPANSION" if realized_state == "EXPANDING" or iv_status == "IV_EXPANSION" else "NO_EXPANSION"
        fake_pressure = 0.0
        if expansion == "VOLATILITY_EXPANSION" and upper(tr.get("trap_decision_impact"), "NEUTRAL") in {"WAIT", "REDUCE", "BLOCK"}:
            fake_pressure += 34
        if upper(pr.get("premium_decision_impact"), "NEUTRAL") in {"WAIT", "REDUCE", "BLOCK"}:
            fake_pressure += 18
        if upper(of.get("low_volume_breakout_warning"), "NO") == "YES":
            fake_pressure += 28
        fake_status = "HIGH" if fake_pressure >= self.fake_breakout_risk_threshold else "MEDIUM" if fake_pressure >= 30 else "LOW"
        if fake_status != "LOW":
            explanation.append("Volatility/trap/premium context raises fake-breakout volatility risk.")
        impact = "BLOCK" if fake_status == "HIGH" and expansion == "VOLATILITY_EXPANSION" else "WAIT" if fake_status in {"HIGH", "MEDIUM"} else "BOOST" if breakout == "READY" else "NEUTRAL"
        dq = "OK" if iv_status != "UNKNOWN" else "PARTIAL"
        if iv_status == "UNKNOWN":
            explanation.append("IV truth is missing; realized volatility is used but IV confidence is partial, not fabricated.")
        return VolatilityCompressionResult(
            realized_volatility_state=realized_state,
            iv_compression_status=iv_status,
            volatility_compression_score=round(clamp(compression_score), 2),
            breakout_readiness=breakout,
            volatility_expansion_status=expansion,
            fake_breakout_volatility_risk=fake_status,
            volatility_decision_impact=impact,
            volatility_explanation=explanation or ["Volatility context is neutral."],
            data_quality=dq,
        )
