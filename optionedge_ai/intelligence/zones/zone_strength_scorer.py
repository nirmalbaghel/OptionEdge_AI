from __future__ import annotations

from statistics import mean
from typing import Any

from .zone_models import ZoneConfig


def _sf(v: Any, d: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return d
        return float(v)
    except Exception:
        return d


class ZoneStrengthScorer:
    """Institutional supply/demand scoring service.

    Scores only evidence present in the supplied candle window. No future rows,
    external OI walls, or generic support/resistance substitutes are consumed.
    """

    def __init__(self, config: ZoneConfig | None = None) -> None:
        self.config = config or ZoneConfig()

    def score(
        self,
        *,
        displacement_candle: dict[str, Any],
        base_candles: list[dict[str, Any]],
        atr: float,
        retest_count: int,
        invalidated: bool,
        flipped: bool = False,
        mtf_alignment_score: float = 0.0,
    ) -> dict[str, Any]:
        atr = max(0.01, float(atr or 0.01))
        high = _sf(displacement_candle.get("high"))
        low = _sf(displacement_candle.get("low"))
        open_ = _sf(displacement_candle.get("open"))
        close = _sf(displacement_candle.get("close"))
        rng = max(0.01, high - low)
        body = abs(close - open_)
        body_ratio = body / rng
        displacement_strength = min(100.0, (rng / atr) * 30.0 + body_ratio * 45.0)

        base_ranges = [max(0.01, _sf(c.get("high")) - _sf(c.get("low"))) for c in base_candles]
        base_range = sum(base_ranges) / max(1, len(base_ranges))
        base_quality = max(0.0, min(100.0, 100.0 - (base_range / atr) * 45.0 - max(0, len(base_candles) - 2) * 5.0))

        upper_wick = max(0.0, high - max(open_, close))
        lower_wick = max(0.0, min(open_, close) - low)
        wick_rejection = min(100.0, max(upper_wick, lower_wick) / rng * 100.0)

        vol = _sf(displacement_candle.get("volume"))
        base_vol = mean([_sf(c.get("volume")) for c in base_candles]) if base_candles else 0.0
        volume_confirmation = 50.0
        if base_vol > 0:
            volume_confirmation = min(100.0, max(0.0, (vol / base_vol) * 55.0))

        freshness = max(0.0, 100.0 - retest_count * self.config.freshness_decay_per_retest)
        flip_bonus = 8.0 if flipped else 0.0
        invalid_penalty = 42.0 if invalidated else 0.0
        score = (
            displacement_strength * 0.27
            + base_quality * 0.20
            + wick_rejection * 0.12
            + volume_confirmation * 0.14
            + freshness * 0.14
            + max(0.0, min(100.0, mtf_alignment_score)) * 0.08
            + flip_bonus
            - invalid_penalty
        )
        return {
            "score": round(max(0.0, min(100.0, score)), 2),
            "displacement_strength": round(displacement_strength, 2),
            "base_quality": round(base_quality, 2),
            "wick_rejection": round(wick_rejection, 2),
            "volume_confirmation": round(volume_confirmation, 2),
            "freshness_score": round(freshness, 2),
            "flip_bonus": round(flip_bonus, 2),
            "invalid_penalty": round(invalid_penalty, 2),
        }
