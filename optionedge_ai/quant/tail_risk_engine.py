from __future__ import annotations

from typing import Iterable, List


class TailRiskEngine:
    def weighted_quantile(self, vals: Iterable[float], weights: Iterable[float], q: float) -> float:
        pairs = sorted(zip([float(v) for v in vals], [float(w) for w in weights]), key=lambda x: x[0])
        if not pairs:
            return 0.0
        total = sum(w for _, w in pairs) or 1.0
        c = 0.0
        for v, w in pairs:
            c += w / total
            if c >= q:
                return v
        return pairs[-1][0]

    def probability_le(self, vals: Iterable[float], weights: Iterable[float], threshold: float) -> float:
        return sum(float(w) for v, w in zip(vals, weights) if float(v) <= threshold)

    def probability_ge(self, vals: Iterable[float], weights: Iterable[float], threshold: float) -> float:
        return sum(float(w) for v, w in zip(vals, weights) if float(v) >= threshold)

    def score(self, p5: float, ev: float, max_loss: float) -> float:
        if max_loss <= 0:
            return 0.0
        left = abs(min(0.0, p5)) / max_loss
        ev_support = max(0.0, min(1.0, ev / max_loss))
        return round(max(0.0, min(100.0, left * 80.0 + (1.0 - ev_support) * 20.0)), 2)
