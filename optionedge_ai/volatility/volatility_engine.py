from __future__ import annotations
import statistics, math
from typing import Sequence
from optionedge_ai.contracts.models import VolatilitySnapshot

class VolatilityEngine:
    def realized_volatility(self, closes: Sequence[float], annualization: int = 252) -> float:
        if len(closes) < 3:
            return 0.15
        rets = [math.log(closes[i] / closes[i-1]) for i in range(1, len(closes)) if closes[i-1] > 0 and closes[i] > 0]
        if len(rets) < 2:
            return 0.15
        return statistics.stdev(rets) * math.sqrt(annualization)

    def snapshot(self, closes: Sequence[float], implied_vol: float, iv_rank: float = 50, iv_percentile: float = 50, skew_score: float = 50) -> VolatilitySnapshot:
        rv = self.realized_volatility(closes)
        state = "NORMAL_IV"
        if iv_percentile >= 75: state = "HIGH_IV"
        elif iv_percentile <= 25: state = "LOW_IV"
        if implied_vol > rv * 1.35: state = "FAVOR_SELLING"
        if implied_vol < rv * 0.80: state = "FAVOR_BUYING"
        expected_move_pct = implied_vol / math.sqrt(252) * 100
        return VolatilitySnapshot(rv, implied_vol, iv_rank, iv_percentile, skew_score, expected_move_pct, state)
