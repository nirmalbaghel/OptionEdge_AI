from __future__ import annotations

from typing import Iterable


class SkewAdjustedPopEngine:
    def probability_of_profit(self, payoffs: Iterable[float], weights: Iterable[float]) -> float:
        return sum(float(w) for p, w in zip(payoffs, weights) if float(p) > 0.0)
