from __future__ import annotations
from typing import Any, Dict


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


class SameDaySmallCapitalGuard:
    """Same-day expiry gate specialized for small-capital accounts.

    It compares expected move, theta/premium decay and cost burden.  Same-day
    debit/long-premium trades are allowed only when edge is strong enough to pay
    for decay and execution cost.
    """

    DEBIT_OR_LONG = {"BULL_CALL_SPREAD", "BEAR_PUT_SPREAD", "DEBIT_SPREAD_MOMENTUM", "LONG_STRADDLE", "LONG_STRANGLE", "BACKSPREAD", "IV_EXPANSION_BREAKOUT"}

    def __init__(self, config: Dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.min_strong_pop = float(cfg.get("same_day_min_pop", 0.56))
        self.min_strong_rr = float(cfg.get("same_day_min_rr", 1.65))
        self.max_premium_capital_pct = float(cfg.get("same_day_max_premium_capital_pct", 1.75))
        self.min_expected_move_to_decay = float(cfg.get("same_day_min_expected_move_to_decay", 1.20))
        self.min_edge_score = float(cfg.get("same_day_min_capital_efficiency_score", 78.0))

    def evaluate(self, *, strategy: str, candidate: Dict[str, Any], available_capital: float, efficiency_score: float) -> Dict[str, Any]:
        strategy_u = str(strategy or "").upper()
        dte = _f(candidate.get("days_to_expiry") or candidate.get("dte") or candidate.get("time_to_expiry_days"), 999.0)
        is_same_day = bool(candidate.get("is_same_day_expiry") or candidate.get("same_day_expiry") or dte <= 0.51)
        if not is_same_day:
            return {"approved": True, "status": "NOT_SAME_DAY", "reasons": [], "is_same_day_expiry": False}

        expected_move = _f(candidate.get("expected_move_pct") or candidate.get("expected_move_percent") or candidate.get("vol_expected_move_pct"))
        decay = max(_f(candidate.get("premium_decay_pct") or candidate.get("theta_decay_pct") or candidate.get("decay_risk_pct")), _f(candidate.get("premium_decay_score")) / 100.0)
        premium = _f(candidate.get("premium_outflow") or candidate.get("net_debit") or candidate.get("debit"))
        pop = _f(candidate.get("probability_of_profit") or candidate.get("pop"), 0.0)
        if pop > 1.0:
            pop /= 100.0
        rr = _f(candidate.get("risk_reward") or candidate.get("rr") or candidate.get("risk_reward_ratio"))
        cap = max(_f(available_capital), 1.0)
        premium_cap_pct = premium / cap * 100.0 if premium else 0.0
        move_to_decay = (expected_move / max(decay, 0.01)) if expected_move or decay else 0.0

        reasons: list[str] = []
        if strategy_u in self.DEBIT_OR_LONG:
            if premium_cap_pct > self.max_premium_capital_pct:
                reasons.append(f"Same-day premium burden {premium_cap_pct:.2f}% exceeds small-capital max {self.max_premium_capital_pct:.2f}%.")
            if expected_move and decay and move_to_decay < self.min_expected_move_to_decay:
                reasons.append(f"Expected move/decay ratio {move_to_decay:.2f} is below {self.min_expected_move_to_decay:.2f}.")
            if pop and pop < self.min_strong_pop:
                reasons.append(f"Same-day POP {pop:.2f} below required {self.min_strong_pop:.2f}.")
            if rr and rr < self.min_strong_rr:
                reasons.append(f"Same-day RR {rr:.2f} below required {self.min_strong_rr:.2f}.")
            if efficiency_score < self.min_edge_score:
                reasons.append(f"Same-day capital efficiency {efficiency_score:.1f} below required {self.min_edge_score:.1f}.")

        return {
            "approved": not reasons,
            "status": "PASS" if not reasons else "BLOCKED",
            "reasons": reasons,
            "is_same_day_expiry": True,
            "expected_move_pct": round(expected_move, 4),
            "premium_decay_pct": round(decay, 4),
            "expected_move_to_decay": round(move_to_decay, 3),
            "premium_capital_pct": round(premium_cap_pct, 3),
            "pop": round(pop, 4),
            "rr": round(rr, 4),
        }
