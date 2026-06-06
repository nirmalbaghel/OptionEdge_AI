from __future__ import annotations
from dataclasses import dataclass, asdict
from typing import Any


def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


def _i(v: Any, default: int = 0) -> int:
    try:
        if v in (None, "", "None", "null"):
            return default
        return int(float(v))
    except Exception:
        return default


@dataclass(frozen=True)
class CapitalGrowthState:
    phase: str
    max_risk_pct: float
    max_trades_per_day: int
    strategy_scope: str
    risk_throttle: str = "NORMAL"
    size_multiplier: float = 1.0
    reason: str = ""
    def to_dict(self): return asdict(self)


class CapitalGrowthLadder:
    """Small-capital compounding ladder with anti-revenge and anti-oversize rules."""
    def resolve(self, capital: float, drawdown_pct: float = 0.0, *, consecutive_losses: int = 0, winning_streak: int = 0, daily_realized_loss_pct: float = 0.0) -> CapitalGrowthState:
        cap = _f(capital); dd = _f(drawdown_pct); losses = _i(consecutive_losses); wins = _i(winning_streak); day_loss = abs(_f(daily_realized_loss_pct))
        if dd <= -5 or losses >= 2 or day_loss >= 1.5:
            return CapitalGrowthState("DEFENSIVE_RECOVERY", 0.30, 1, "A_GRADE_DEFINED_RISK_ONLY", "LOSS_CLUSTER_DEFENSIVE", 0.50, "Drawdown/loss cluster requires defensive recovery mode.")
        if cap <= 30000:
            return CapitalGrowthState("MICRO_CAPITAL", 1.25, 1, "A_GRADE_NARROW_DEFINED_RISK_ONLY", "ANTI_OVERSIZE" if wins >= 3 else "NORMAL", 0.75 if wins >= 3 else 1.0, "Micro capital: preserve capital, prefer narrow defined-risk trades.")
        if cap <= 75000:
            return CapitalGrowthState("SMALL_CAPITAL", 1.75, 2, "A_OR_B_GRADE_DEFINED_RISK", "ANTI_OVERSIZE" if wins >= 3 else "NORMAL", 0.80 if wins >= 3 else 1.0, "Small capital: allow A-grade and reduced-size B-grade defined-risk trades.")
        if cap <= 200000:
            return CapitalGrowthState("GROWTH_CAPITAL", 1.50, 3, "DEFINED_RISK_PLUS_VALIDATED_INCOME", "NORMAL", 1.0, "Growth capital: broaden only to validated income/defined-risk structures.")
        return CapitalGrowthState("STANDARD_CAPITAL", 1.25, 4, "VALIDATED_STRATEGY_SET", "NORMAL", 1.0, "Standard capital: use validated strategy set with portfolio controls.")
