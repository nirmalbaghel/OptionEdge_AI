from __future__ import annotations
from datetime import date, datetime
from typing import Dict, Any


class ExpiryDayRiskController:
    """Expiry-day hard gate for option strategies.

    Previous behavior blocked only short-gamma expiry trades. The 2026-05-26
    dashboard incident showed that same-day directional debit spreads can also
    lose quickly through theta/premium collapse even when direction is broadly
    correct. This controller now treats high premium-decay same-day debit spreads
    as a first-class hard block or size-reduction signal.
    """

    DEBIT_NAMES = ("BULL_CALL", "BEAR_PUT", "DEBIT", "LONG_CALL_SPREAD", "LONG_PUT_SPREAD")

    def evaluate(
        self,
        expiry: str | None,
        strategy_family: str = "",
        current_time: str | None = None,
        allow_short_gamma_on_expiry: bool = False,
        strategy_name: str = "",
        premium_decay_risk: str | None = None,
        premium_momentum: str | None = None,
        block_same_day_debit_decay: bool = True,
    ) -> Dict[str, Any]:
        today = date.today()
        expiry_date = self._parse_date(expiry)
        days_to_expiry = (expiry_date - today).days if expiry_date else None
        is_expiry = days_to_expiry == 0
        family_u = str(strategy_family or "").upper()
        name_u = str(strategy_name or "").upper()
        decay = str(premium_decay_risk or "UNKNOWN").upper()
        momentum = str(premium_momentum or "UNKNOWN").upper()
        short_gamma = "VOLATILITY_SELLING" in family_u or "SHORT" in family_u
        debit_spread = any(x in name_u for x in self.DEBIT_NAMES) or "DIRECTIONAL_SPREAD" in family_u

        reason = "OK"
        action = "ALLOW"
        blocked = False
        size_multiplier = 1.0
        if is_expiry and short_gamma and not allow_short_gamma_on_expiry:
            blocked = True
            action = "REJECT"
            reason = "EXPIRY_SHORT_GAMMA_BLOCK"
        elif is_expiry and debit_spread and block_same_day_debit_decay and decay in {"HIGH", "EXTREME"}:
            blocked = True
            action = "REJECT"
            reason = "SAME_DAY_DEBIT_SPREAD_PREMIUM_DECAY_BLOCK"
            size_multiplier = 0.0
        elif is_expiry and debit_spread and momentum not in {"STRONG", "EXPANDING", "POSITIVE", "BULLISH", "BEARISH"}:
            action = "REDUCE_SIZE_OR_WAIT"
            reason = "SAME_DAY_DEBIT_SPREAD_NEEDS_STRONG_PREMIUM_MOMENTUM"
            size_multiplier = 0.5
        return {
            "is_expiry_day": is_expiry,
            "days_to_expiry": days_to_expiry if days_to_expiry is not None else "UNKNOWN",
            "debit_spread": debit_spread,
            "short_gamma": short_gamma,
            "premium_decay_risk": decay,
            "premium_momentum": momentum,
            "blocked": blocked,
            "action": action,
            "size_multiplier": size_multiplier,
            "reason": reason,
        }

    def _parse_date(self, value: str | None):
        if not value:
            return None
        try:
            return datetime.fromisoformat(str(value)[:10]).date()
        except Exception:
            return None
