from __future__ import annotations
from typing import Any, Dict, Iterable, List
from optionedge_ai.contracts.models import StrategyCandidate


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


class SmallCapitalCandidateOptimizer:
    """Ranks strategy candidates *before* strike/final plan selection.

    Exact affordability is still enforced later by UnifiedCapitalGate after the
    real strategy legs are built.  This optimizer prevents the selector from
    wasting the first attempt on small-capital-hostile structures when a more
    capital-efficient defined-risk alternative is already available.
    """

    PRIORITY = {
        "bull_call_spread": 1.18,
        "bear_put_spread": 1.18,
        "bull_put_spread": 1.13,
        "bear_call_spread": 1.13,
        "debit_spread_momentum": 1.12,
        "iron_condor": 1.04,
        "iron_fly": 1.02,
        "calendar_spread": 0.96,
        "diagonal_spread": 0.96,
        "backspread": 0.92,
        "ratio_spread": 0.75,
        "synthetic_future_arbitrage": 0.55,
        "delta_neutral_short_straddle": 0.40,
        "delta_neutral_short_strangle": 0.40,
    }
    CONVEX_BREAKOUT = {"backspread", "iv_expansion_breakout", "debit_spread_momentum", "bull_call_spread", "bear_put_spread"}
    CREDIT_RANGE = {"iron_condor", "iron_fly", "bull_put_spread", "bear_call_spread", "vrp_harvesting"}

    def __init__(self, config: Dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.small_capital_threshold = float(cfg.get("small_capital_threshold", 75000.0))
        self.micro_capital_threshold = float(cfg.get("micro_capital_threshold", 30000.0))
        self.max_complex_rank_penalty = float(cfg.get("complex_strategy_penalty", 18.0))
        self.breakout_convex_bonus = float(cfg.get("breakout_convex_bonus", 7.0))
        self.range_credit_bonus = float(cfg.get("range_credit_bonus", 5.0))

    def rank(self, candidates: Iterable[StrategyCandidate], *, available_capital: float, regime: Any = None, volatility_report: Any = None, chain: Any = None) -> List[StrategyCandidate]:
        rows = list(candidates or [])
        if not self.enabled:
            return rows
        capital = _f(available_capital)
        if capital <= 0 or capital > self.small_capital_threshold:
            return rows
        regime_value = str(getattr(getattr(regime, "primary_regime", regime), "value", getattr(regime, "primary_regime", regime)) or "").upper()
        vol_regime = str(getattr(volatility_report, "vol_regime", "") or getattr(volatility_report, "volatility_state", "")).upper()
        iv_rank = _f(getattr(volatility_report, "iv_rank", 0.0))
        liquidity = _f(getattr(chain, "liquidity_score", 50.0), 50.0)
        for c in rows:
            name = str(getattr(c.profile, "name", "")).lower()
            risk_type = str(getattr(c.profile, "risk_type", "")).upper()
            multiplier = self.PRIORITY.get(name, 0.88 if risk_type == "DEFINED_RISK" else 0.70)
            adj = float(c.score or 0.0) * multiplier
            reasons = []
            if capital <= self.micro_capital_threshold and risk_type != "DEFINED_RISK":
                adj -= self.max_complex_rank_penalty
                reasons.append("Micro capital prioritizes narrow defined-risk strategies before complex/high-margin structures")
            if regime_value in {"BREAKOUT", "TREND_UP", "TREND_DOWN", "RANGE_EXPANSION"} and name in self.CONVEX_BREAKOUT:
                adj += self.breakout_convex_bonus
                reasons.append("Breakout/trend regime gives small-capital convex/defined-risk priority")
            if regime_value in {"SIDEWAYS", "LOW_VOL"} and name in self.CREDIT_RANGE and iv_rank >= 45:
                adj += self.range_credit_bonus
                reasons.append("Range/high-IV context gives controlled credit/defined-risk priority")
            if liquidity < 55 and name in {"ratio_spread", "calendar_spread", "synthetic_future_arbitrage"}:
                adj -= 10
                reasons.append("Low liquidity penalizes complex structures for small capital")
            c.score_breakdown["small_capital_pre_rank_score"] = round(adj, 2)
            c.score_breakdown["small_capital_original_score"] = round(float(c.score or 0.0), 2)
            c.score_breakdown["small_capital_rank_multiplier"] = round(multiplier, 3)
            if reasons:
                c.reasons.extend([r for r in reasons if r not in c.reasons])
        rows.sort(key=lambda x: (float(x.score_breakdown.get("small_capital_pre_rank_score", x.score or 0.0)), float(x.score or 0.0)), reverse=True)
        for i, c in enumerate(rows, 1):
            c.rank = i
        return rows
