from __future__ import annotations

from datetime import date, datetime
from typing import Any

from optionedge_ai.contracts.enums import StrategyFamily
from .models import IntelligenceCheck
from .utils import clamp, enum_value, safe_float


class OptionPremiumRiskEngine:
    """Options-specific safety gate: IV, theta decay, spread, liquidity, expiry and premium expansion.

    v11.28.25 hardening:
    - Directional/debit spreads are no longer allowed on same-day expiry when
      premium/theta decay is HIGH/EXTREME unless the user explicitly relaxes the
      rule from config.
    - The check records expiry age, strategy risk type and whether the decision
      was a hard block, so dashboard/reporting can explain *why* a bullish signal
      was still unsafe.
    """

    DEBIT_KEYWORDS = ("long", "debit", "bull_call", "bear_put", "iv_expansion", "backspread")
    SHORT_PREMIUM_KEYWORDS = ("short", "condor", "fly", "vrp", "credit")

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, "get", None)
        if callable(getter):
            try:
                return getter(key, default)
            except Exception:
                return default
        return default

    def evaluate(self, strategy_profile: Any, chain: Any, volatility: Any, prediction: dict | None = None, strike: Any = None) -> IntelligenceCheck:
        prediction = prediction or {}
        name = getattr(strategy_profile, "name", str(strategy_profile or "UNKNOWN"))
        name_l = str(name or "").lower()
        family = enum_value(getattr(strategy_profile, "family", "UNKNOWN"))
        iv_rank = safe_float(getattr(volatility, "iv_rank", 50), 50)
        iv_pct = safe_float(getattr(volatility, "iv_percentile", 50), 50)
        spread_score = safe_float(getattr(chain, "spread_score", 50), 50)
        liquidity_score = safe_float(getattr(chain, "liquidity_score", 50), 50)
        oi_score = safe_float(getattr(chain, "oi_score", 50), 50)
        premium_decay = str(prediction.get("premium_decay_risk") or "UNKNOWN").upper()
        premium_momentum = str(prediction.get("premium_momentum") or prediction.get("premium_momentum_state") or "UNKNOWN").upper()
        fakeout = str(prediction.get("fakeout_risk") or "UNKNOWN").upper()
        expiry = self._resolve_expiry(chain=chain, strike=strike, prediction=prediction)
        days_to_expiry = self._days_to_expiry(expiry)
        same_day_expiry = days_to_expiry == 0
        expiry_week = days_to_expiry is not None and 0 <= days_to_expiry <= int(self._get("option_premium_risk.expiry_week_days", 2))
        block_same_day_decay = bool(self._get("option_premium_risk.block_same_day_high_decay_debit_spreads", True))
        require_momentum = bool(self._get("option_premium_risk.require_premium_momentum_on_expiry", True))

        reasons = []
        warnings = []
        hard = False
        score = 70.0

        if spread_score < 40:
            hard = True; score -= 35; reasons.append("Bid-ask spread too wide for safe option execution")
        elif spread_score < 55:
            score -= 12; warnings.append("Spread score is only moderate")
        if liquidity_score < 40:
            hard = True; score -= 35; reasons.append("Option liquidity is too weak")
        elif liquidity_score < 55:
            score -= 10; warnings.append("Liquidity is only moderate")
        if oi_score < 38:
            score -= 12; warnings.append("OI quality is weak; support/resistance confirmation unreliable")

        option_buying_like = family == StrategyFamily.VOLATILITY_BUYING.value or family == StrategyFamily.DIRECTIONAL_SPREADS.value or any(x in name_l for x in self.DEBIT_KEYWORDS)
        short_premium_like = family == StrategyFamily.VOLATILITY_SELLING.value or any(x in name_l for x in self.SHORT_PREMIUM_KEYWORDS)
        debit_spread_like = any(x in name_l for x in ("bull_call", "bear_put", "debit", "long_call_spread", "long_put_spread"))

        if debit_spread_like and same_day_expiry and block_same_day_decay and premium_decay in {"HIGH", "EXTREME"}:
            hard = True
            score = min(score, 28.0)
            reasons.append("Same-day expiry debit spread blocked: premium/theta decay risk is high and move must be immediate")
        elif debit_spread_like and same_day_expiry and require_momentum and premium_momentum not in {"STRONG", "EXPANDING", "POSITIVE", "BULLISH", "BEARISH"}:
            hard = True
            score = min(score, 40.0)
            reasons.append("Same-day expiry debit spread blocked: premium momentum is not strong enough")
        elif option_buying_like and expiry_week and premium_decay in {"HIGH", "EXTREME"}:
            score -= 20
            warnings.append("Expiry-week option buying/debit spread has elevated premium decay risk")

        if option_buying_like and (iv_rank >= 70 or iv_pct >= 75) and premium_decay in {"HIGH", "EXTREME"}:
            hard = True; score = min(score, 38); reasons.append("Option buying blocked: IV expensive and premium decay risk high")
        elif option_buying_like and (iv_rank >= 65 or premium_decay == "HIGH"):
            score -= 16; warnings.append("Option buying has elevated premium/decay risk")
        if short_premium_like and fakeout in {"HIGH", "EXTREME"}:
            hard = True; score = min(score, 42); reasons.append("Short premium blocked because fakeout/expansion risk is high")
        if strike is not None:
            legs = getattr(strike, "legs", []) or []
            unresolved = [getattr(l, "symbol_hint", "UNKNOWN") for l in legs if not getattr(l, "price", None)]
            if unresolved:
                warnings.append("Some selected legs do not have fresh option premium prices")
                score -= 4

        score = clamp(score)
        return IntelligenceCheck(
            name="option_premium_risk_engine",
            approved=not hard,
            action="REJECT" if hard else ("WATCH" if score < 70 else "ALLOW"),
            score=round(score, 2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons or ["Option premium, spread and liquidity risk accepted"],
            warnings=warnings,
            metrics={
                "strategy": name,
                "strategy_family": family,
                "debit_spread_like": debit_spread_like,
                "same_day_expiry": same_day_expiry,
                "expiry": expiry or "",
                "days_to_expiry": days_to_expiry if days_to_expiry is not None else "UNKNOWN",
                "iv_rank": iv_rank,
                "iv_percentile": iv_pct,
                "spread_score": spread_score,
                "liquidity_score": liquidity_score,
                "oi_score": oi_score,
                "premium_decay_risk": premium_decay,
                "premium_momentum": premium_momentum,
                "fakeout_risk": fakeout,
                "hard_block": hard,
            },
        )

    def _resolve_expiry(self, *, chain: Any, strike: Any, prediction: dict) -> str:
        candidates = [
            getattr(chain, "expiry", None),
            getattr(strike, "expiry", None),
            prediction.get("expiry"),
            prediction.get("selected_expiry"),
        ]
        for leg in (getattr(strike, "legs", []) or []):
            candidates.append(getattr(leg, "expiry", None))
        for value in candidates:
            if value not in (None, "", "None", "null"):
                return str(value)[:10]
        return ""

    def _days_to_expiry(self, expiry: str | None) -> int | None:
        if not expiry:
            return None
        try:
            exp = datetime.fromisoformat(str(expiry)[:10]).date()
            return (exp - date.today()).days
        except Exception:
            return None
