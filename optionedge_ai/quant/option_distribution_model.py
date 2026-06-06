from __future__ import annotations

import math
from typing import Any, Dict, Iterable, List, Tuple

from optionedge_ai.contracts.models import OptionLeg
from optionedge_ai.quant.models import DistributionScenario


class OptionDistributionModel:
    """Risk-neutral terminal distribution for options strategy evaluation.

    The model uses a lognormal IV-implied terminal distribution with bounded skew
    tilting. It is deterministic and uses only live/dynamic inputs passed from the
    current market/chain/volatility context; it never invents fake market data.
    """

    def __init__(self, settings: Any | None = None) -> None:
        self.settings = settings
        self.risk_free_rate = float(self._get("quant_scenario.risk_free_rate", self._get("greeks.risk_free_rate", 0.065)))
        self.scenario_points = int(self._get("quant_scenario.scenario_points", 401))
        self.sigma_width = float(self._get("quant_scenario.sigma_width", 4.0))
        self.min_dte_hours = float(self._get("quant_scenario.min_dte_hours", 1.0))

    def build(self, *, spot: float, legs: List[OptionLeg], implied_vol: float, dte_days: float, skew: float = 0.0) -> Tuple[List[float], List[float], Dict[str, Any]]:
        spot = float(spot or 0.0)
        if spot <= 0:
            return [], [], {"quality": 0.0, "reason": "INVALID_SPOT"}
        iv = max(0.01, min(3.0, float(implied_vol or 0.0)))
        dte_days = max(self.min_dte_hours / 24.0, float(dte_days or 0.0))
        t = dte_days / 365.0
        sigma_t = max(0.0001, iv * math.sqrt(t))
        strikes = [float(l.strike) for l in legs] or [spot]
        move = max(spot * sigma_t * self.sigma_width, abs(max(strikes) - min(strikes)) * 1.2, spot * 0.002)
        lo = max(1.0, min(spot, min(strikes)) - move)
        hi = max(spot, max(strikes)) + move
        points = max(101, self.scenario_points + (1 - self.scenario_points % 2))
        grid = [lo + (hi - lo) * i / (points - 1) for i in range(points)]
        weights = self._weights(grid, spot, iv, t, skew)
        expected_move = spot * iv * math.sqrt(t)
        quality = 100.0
        if iv <= 0.02:
            quality -= 25
        if dte_days < (self.min_dte_hours / 24.0) * 1.1:
            quality -= 10
        return grid, weights, {
            "quality": round(max(0.0, quality), 2),
            "implied_vol": iv,
            "dte_days": dte_days,
            "expected_move_1sigma": expected_move,
            "expected_move_low": spot - expected_move,
            "expected_move_high": spot + expected_move,
            "grid_low": lo,
            "grid_high": hi,
            "scenario_points": points,
            "skew_tilt": skew,
        }

    def scenarios(self, grid: Iterable[float], weights: Iterable[float], spot: float, payoffs: Iterable[float]) -> List[DistributionScenario]:
        out = []
        for s, w, p in zip(grid, weights, payoffs):
            ret = (float(s) - spot) / spot * 100.0 if spot else 0.0
            out.append(DistributionScenario(float(s), float(w), float(p), ret))
        return out

    def _weights(self, grid: List[float], spot: float, iv: float, t: float, skew: float) -> List[float]:
        sigma = max(0.0001, iv * math.sqrt(t))
        mu = math.log(spot) + (self.risk_free_rate - 0.5 * iv * iv) * t
        vals: List[float] = []
        skew = max(-1.25, min(1.25, float(skew or 0.0)))
        for s in grid:
            x = max(1e-9, float(s))
            z = (math.log(x) - mu) / sigma
            pdf = math.exp(-0.5 * z * z) / (x * sigma * math.sqrt(2 * math.pi))
            tail = (spot - x) / max(spot, 1.0)
            tilt = max(0.05, 1.0 + skew * tail)
            vals.append(max(0.0, pdf * tilt))
        total = sum(vals) or 1.0
        return [v / total for v in vals]

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default) if self.settings is not None else default
        except Exception:
            return default
