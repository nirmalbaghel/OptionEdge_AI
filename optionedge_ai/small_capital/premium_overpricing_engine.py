from __future__ import annotations
from typing import Any, Dict


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


class PremiumOverpricingEngine:
    """Vol-surface aware premium-overpricing check for small capital.

    Debit/long-premium strategies are penalized or blocked when implied vol is
    rich versus realized vol/IV history and expected value is not strong enough.
    """

    LONG_PREMIUM = {"BULL_CALL_SPREAD", "BEAR_PUT_SPREAD", "DEBIT_SPREAD_MOMENTUM", "LONG_STRADDLE", "LONG_STRANGLE", "BACKSPREAD", "IV_EXPANSION_BREAKOUT", "CALENDAR_SPREAD"}

    def __init__(self, config: Dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.max_iv_rv_ratio = float(cfg.get("max_iv_rv_ratio_for_debit", 1.45))
        self.max_iv_rank_for_debit = float(cfg.get("max_iv_rank_for_debit", 72.0))
        self.min_ev_when_overpriced = float(cfg.get("min_ev_when_overpriced", 0.0))
        self.max_overpricing_score = float(cfg.get("max_overpricing_score", 70.0))

    def evaluate(self, *, strategy: str, candidate: Dict[str, Any]) -> Dict[str, Any]:
        strategy_u = str(strategy or "").upper()
        atm_iv = _f(candidate.get("atm_iv") or candidate.get("implied_vol") or candidate.get("iv"))
        realized = _f(candidate.get("realized_vol") or candidate.get("rv"))
        iv_rank = _f(candidate.get("iv_rank"))
        iv_percentile = _f(candidate.get("iv_percentile"))
        expected_value = _f(candidate.get("expected_value") or candidate.get("ev") or candidate.get("net_expected_value"))
        ratio = atm_iv / realized if atm_iv > 0 and realized > 0 else 0.0
        overpricing_score = 0.0
        if ratio:
            overpricing_score += max(0.0, (ratio - 1.0) * 55.0)
        overpricing_score += max(iv_rank, iv_percentile) * 0.35
        overpricing_score = min(100.0, overpricing_score)

        reasons: list[str] = []
        if strategy_u in self.LONG_PREMIUM:
            if ratio and ratio > self.max_iv_rv_ratio and expected_value <= self.min_ev_when_overpriced:
                reasons.append(f"IV/RV ratio {ratio:.2f} is rich for debit/long-premium strategy without positive EV.")
            if max(iv_rank, iv_percentile) > self.max_iv_rank_for_debit and expected_value <= self.min_ev_when_overpriced:
                reasons.append(f"IV rank/percentile {max(iv_rank, iv_percentile):.1f} is expensive for small-capital debit entry.")
            if overpricing_score > self.max_overpricing_score and expected_value <= self.min_ev_when_overpriced:
                reasons.append(f"Premium overpricing score {overpricing_score:.1f} exceeds {self.max_overpricing_score:.1f}.")

        return {
            "approved": not reasons,
            "status": "PASS" if not reasons else "BLOCKED",
            "reasons": reasons,
            "atm_iv": round(atm_iv, 6),
            "realized_vol": round(realized, 6),
            "iv_rv_ratio": round(ratio, 4),
            "iv_rank": round(iv_rank, 2),
            "iv_percentile": round(iv_percentile, 2),
            "premium_overpricing_score": round(overpricing_score, 2),
        }
