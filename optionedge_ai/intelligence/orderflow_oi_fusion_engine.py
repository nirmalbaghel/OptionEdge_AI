from __future__ import annotations

from typing import Any

from .models import IntelligenceCheck
from .utils import clamp, safe_float


class OrderflowOIFusionEngine:
    """Fuses price action, OI walls, PCR, volume/OI and professional order-flow proxies."""

    def evaluate(self, market: Any, chain: Any, professional_context: Any = None, prediction: dict | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        spot = safe_float(getattr(market, "spot_price", 0.0), 0.0)
        pcr = safe_float(getattr(chain, "pcr", 1.0), 1.0)
        oi_score = safe_float(getattr(chain, "oi_score", 50), 50)
        ce_wall = safe_float(getattr(chain, "ce_oi_wall", 0.0), 0.0)
        pe_wall = safe_float(getattr(chain, "pe_oi_wall", 0.0), 0.0)
        volume_score = safe_float(getattr(market, "volume_score", 50), 50)
        order_bias = "NEUTRAL"
        order_score = 50.0
        if professional_context and getattr(professional_context, "order_flow", None):
            order_bias = str(getattr(professional_context.order_flow, "bias", "NEUTRAL") or "NEUTRAL").upper()
            order_score = safe_float(getattr(professional_context.order_flow, "score", 50), 50)
        prediction_bias = str(prediction.get("market_move_bias") or prediction.get("next_candle_bias") or "NEUTRAL").upper()
        reasons = []
        warnings = []
        hard = False
        bullish = 0.0
        bearish = 0.0
        if pcr >= 1.05:
            bullish += 12
        elif pcr <= 0.85:
            bearish += 12
        if pe_wall and spot and pe_wall < spot:
            bullish += 10; reasons.append("PE OI wall below spot suggests support")
        if ce_wall and spot and ce_wall > spot:
            bearish += 8; warnings.append("CE OI wall above spot may cap upside")
        if order_bias == "BULLISH": bullish += max(0, order_score - 45) * 0.35
        if order_bias == "BEARISH": bearish += max(0, order_score - 45) * 0.35
        if "BULL" in prediction_bias: bullish += 8
        if "BEAR" in prediction_bias: bearish += 8
        if oi_score < 35:
            hard = True; reasons.append("OI score too weak for options decision confirmation")
        if volume_score < 35:
            warnings.append("Underlying volume confirmation is weak")
        if abs(bullish - bearish) < 8:
            bias = "NEUTRAL"
        else:
            bias = "BULLISH" if bullish > bearish else "BEARISH"
        score = clamp(50 + abs(bullish - bearish) + (oi_score - 50) * 0.22 + (volume_score - 50) * 0.12)
        if hard: score = min(score, 38)
        return IntelligenceCheck(
            name="orderflow_oi_fusion_engine",
            approved=not hard,
            action="REJECT" if hard else ("WATCH" if bias == "NEUTRAL" else "ALLOW"),
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings or bias == "NEUTRAL" else "INFO"),
            reasons=reasons or [f"OI/volume/order-flow fused bias={bias}, score={round(score,2)}"],
            warnings=warnings,
            metrics={"bias": bias, "pcr": pcr, "oi_score": oi_score, "volume_score": volume_score, "ce_oi_wall": ce_wall, "pe_oi_wall": pe_wall, "order_flow_bias": order_bias, "prediction_bias": prediction_bias},
        )
