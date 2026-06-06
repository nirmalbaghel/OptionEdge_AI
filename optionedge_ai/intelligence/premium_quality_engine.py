from __future__ import annotations

from typing import Any, Dict, List

from .models import IntelligenceCheck
from .utils import clamp, safe_float


class PremiumQualityEngine:
    """Evaluates whether selected option premium is worth paying/receiving.

    Direction can be correct but option premium can still be poor because of wide
    spread, IV crush risk, theta decay, weak delta, low OI, or bad strike quality.
    """

    def evaluate(self, *, strategy_profile: Any, chain: Any, volatility: Any, strike: Any = None,
                 prediction: Dict[str, Any] | None = None) -> IntelligenceCheck:
        prediction = prediction or {}
        name = getattr(strategy_profile, "name", str(strategy_profile or "UNKNOWN"))
        spread = safe_float(getattr(chain, "spread_score", 55), 55) if chain is not None else 55
        liquidity = safe_float(getattr(chain, "liquidity_score", 55), 55) if chain is not None else 55
        oi = safe_float(getattr(chain, "oi_score", 55), 55) if chain is not None else 55
        iv_rank = safe_float(getattr(volatility, "iv_rank", 50), 50) if volatility is not None else 50
        iv_pct = safe_float(getattr(volatility, "iv_percentile", 50), 50) if volatility is not None else 50
        decay = str(prediction.get("premium_decay_risk") or "UNKNOWN").upper()
        entry_grade = str(prediction.get("entry_quality_grade") or "UNKNOWN").upper()
        direction_score = safe_float(prediction.get("confidence", prediction.get("direction_confidence", 50)), 50)
        reasons: List[str] = []
        warnings: List[str] = []
        score = 74.0
        hard = False
        option_buying = any(x in name for x in ("long", "debit", "bull_call", "bear_put", "iv_expansion", "backspread"))
        credit_defined = any(x in name for x in ("bull_put", "bear_call", "iron", "condor", "fly", "calendar"))

        if spread < 45:
            hard = True; score -= 30; reasons.append("Premium quality failed because bid-ask spread is too wide.")
        elif spread < 60:
            score -= 9; warnings.append("Premium spread quality is moderate; avoid chasing entry price.")
        if liquidity < 45:
            hard = True; score -= 30; reasons.append("Premium quality failed because selected option liquidity is weak.")
        elif liquidity < 60:
            score -= 8; warnings.append("Option liquidity is moderate; use limit orders only.")
        if oi < 42:
            score -= 10; warnings.append("OI quality is weak; strike support/resistance confidence is lower.")
        if option_buying:
            if (iv_rank >= 70 or iv_pct >= 75) and decay in {"HIGH", "EXTREME"} and entry_grade not in {"A", "A+", "STRONG"}:
                hard = True; score = min(score, 42); reasons.append("Expensive option buying blocked because IV/theta risk is high and momentum quality is not strong.")
            elif iv_rank >= 65 or decay == "HIGH":
                score -= 12; warnings.append("Option buying premium is expensive; require momentum continuation.")
        if credit_defined and iv_rank < 25:
            score -= 8; warnings.append("Credit spread premium may be too cheap; reward may not justify risk.")
        if direction_score < 55 and option_buying:
            score -= 10; warnings.append("Premium buying needs stronger directional confidence.")

        if strike is not None:
            legs = list(getattr(strike, "legs", []) or [])
            stale_price = [getattr(l, "symbol_hint", "UNKNOWN") for l in legs if getattr(l, "price", None) in (None, 0)]
            if stale_price:
                score -= 5
                warnings.append("Some legs have missing/stale premium; final broker quote must refresh before order.")
        score = clamp(score)
        return IntelligenceCheck(
            name="premium_quality_engine",
            approved=not hard,
            action="REJECT" if hard else ("WATCH" if score < 68 else "ALLOW"),
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or ["Option premium quality accepted."],
            warnings=warnings,
            metrics={"strategy": name, "spread_score": spread, "liquidity_score": liquidity, "oi_score": oi, "iv_rank": iv_rank, "iv_percentile": iv_pct, "premium_decay_risk": decay, "entry_quality_grade": entry_grade, "direction_confidence": direction_score},
        )
