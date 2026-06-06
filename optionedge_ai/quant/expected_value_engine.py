from __future__ import annotations

from typing import Iterable


class ExpectedValueEngine:
    def weighted_ev(self, payoffs: Iterable[float], weights: Iterable[float]) -> float:
        return sum(float(p) * float(w) for p, w in zip(payoffs, weights))

    def expected_r(self, ev: float, max_loss: float) -> float:
        return float(ev) / abs(float(max_loss)) if max_loss else 0.0
