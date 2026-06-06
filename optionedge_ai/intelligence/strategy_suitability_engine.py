from __future__ import annotations

from typing import Any

from optionedge_ai.contracts.enums import MarketRegime, StrategyFamily
from .models import IntelligenceCheck
from .utils import clamp, enum_value, safe_float


class StrategySuitabilityEngine:
    """Dynamic Market Regime -> Best Strategy suitability gate."""

    def evaluate(self, strategy_profile: Any, regime: Any, mtf_check: IntelligenceCheck, market_check: IntelligenceCheck, volatility: Any, prediction: dict | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        name = getattr(strategy_profile, "name", str(strategy_profile or "UNKNOWN"))
        family = enum_value(getattr(strategy_profile, "family", "UNKNOWN"))
        primary = enum_value(getattr(regime, "primary_regime", None))
        vol_state = enum_value(getattr(volatility, "volatility_state", "UNKNOWN"))
        iv_rank = safe_float(getattr(volatility, "iv_rank", 50), 50)
        permission = str(prediction.get("trade_permission_impact") or "").upper()
        reasons = []
        warnings = []
        hard = False
        score = 62.0

        best = [enum_value(x) for x in getattr(strategy_profile, "best_regimes", [])]
        avoid = [enum_value(x) for x in getattr(strategy_profile, "avoid_regimes", [])]
        if primary in best:
            score += 22; reasons.append(f"Strategy {name} is suitable for regime {primary}")
        if primary in avoid:
            score -= 35; hard = True; reasons.append(f"Strategy {name} avoids regime {primary}")

        is_directional = family == StrategyFamily.DIRECTIONAL_SPREADS.value or any(x in name for x in ("bull", "bear", "momentum", "breakout", "oi_shift"))
        is_option_buying = family == StrategyFamily.VOLATILITY_BUYING.value or name in {"bull_call_spread", "bear_put_spread", "debit_spread_momentum", "long_straddle", "long_strangle", "iv_expansion_breakout", "backspread"}
        is_short_premium = family == StrategyFamily.VOLATILITY_SELLING.value or name in {"iron_condor", "iron_fly", "delta_neutral_short_straddle", "delta_neutral_short_strangle", "vrp_harvesting"}

        structure = mtf_check.metrics.get("structure_direction", "NEUTRAL")
        if is_directional and not mtf_check.approved:
            hard = True; score = min(score, 35); reasons.append("Directional strategy cannot pass without hard MTF alignment")
        if is_directional and primary in {"SIDEWAYS", "CHOPPY", "LOW_VOL"} and structure == "NEUTRAL":
            hard = True; score = min(score, 40); reasons.append("Directional trade blocked in sideways/choppy structure")
        if is_option_buying and primary in {"SIDEWAYS", "CHOPPY", "LOW_VOL"} and iv_rank >= 55:
            hard = True; score = min(score, 42); reasons.append("Option buying/spread blocked: no trend plus expensive volatility")
        if is_short_premium and primary in {"BREAKOUT", "RANGE_EXPANSION", "HIGH_VOL", "EVENT_RISK"}:
            hard = True; score = min(score, 42); reasons.append("Short premium strategy blocked in expansion/event-risk regime")
        if permission == "BLOCK_NO_TRADE":
            hard = True; score = min(score, 30); reasons.append("Prediction permission blocks any strategy selection")
        elif permission == "REDUCE_SIZE":
            warnings.append("Prediction recommends reduced size")
            score -= 5

        if not market_check.approved:
            hard = True; score = min(score, 34); reasons.append("Market tradability failed before strategy selection")
        score = clamp(score)
        return IntelligenceCheck(
            name="strategy_suitability_engine",
            approved=not hard,
            action="REJECT" if hard else ("WATCH" if score < 75 else "ALLOW"),
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or [f"Strategy {name} accepted for regime {primary}"],
            warnings=warnings,
            metrics={"strategy": name, "family": family, "regime": primary, "volatility_state": vol_state, "iv_rank": iv_rank, "structure_direction": structure, "suitable_score": round(score, 2)},
        )
