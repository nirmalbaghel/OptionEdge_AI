from __future__ import annotations
from typing import List
from .models import ExpiryVolSurface, SkewSnapshot


class SkewCurveEngine:
    def evaluate(self, surface: ExpiryVolSurface) -> SkewSnapshot:
        atm = float(surface.atm_iv or 0.0)
        put = float(surface.put_skew_5pct or 0.0)
        call = float(surface.call_skew_5pct or 0.0)
        warnings = list(surface.warnings)
        if atm <= 0:
            return SkewSnapshot(surface.instrument, surface.expiry, surface.spot, 0.0, 0.0, 0.0, 0.0, "UNKNOWN", "UNKNOWN", "NO_TRADE_IV_UNAVAILABLE", [*warnings, "ATM_IV_UNAVAILABLE"])
        # 0-100 score where 50 neutral, high = put skew / downside insurance expensive.
        raw = 50.0 + (put - call) * 600.0
        score = max(0.0, min(100.0, raw))
        if put >= 0.08:
            state = "STEEP_PUT_SKEW"
            rec = "Avoid expensive long puts; prefer defined-risk bullish put credit or wait for skew cool-off."
        elif call >= 0.06:
            state = "CALL_WING_RICH"
            rec = "Call wing is expensive; avoid chasing calls unless breakout probability is strong."
        elif abs(put - call) <= 0.025:
            state = "FLAT_SKEW"
            rec = "Flat skew supports directional debit spreads if trend and execution gates pass."
        else:
            state = "BALANCED_SKEW"
            rec = "Skew is usable; let regime and EV gate choose strategy."
        prev = "UNKNOWN"
        diag = surface.surface_points[:]
        if len(diag) >= 2:
            prev = "STEEPENING" if abs(put) + abs(call) > 0.07 else "STABLE"
        return SkewSnapshot(surface.instrument, surface.expiry, surface.spot, round(atm, 6), round(put, 6), round(call, 6), round(score, 2), state, prev, rec, warnings)
