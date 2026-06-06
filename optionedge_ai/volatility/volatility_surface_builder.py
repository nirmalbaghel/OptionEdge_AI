from __future__ import annotations

import math
from datetime import datetime, date
from statistics import median
from typing import Any, Dict, Iterable, List, Optional

from .black_scholes import implied_volatility, greeks
from .models import ExpiryVolSurface, VolatilityPoint


def _num(v: Any, default: float = 0.0) -> float:
    try:
        if v is None or v == "":
            return default
        x = float(v)
        if math.isnan(x) or math.isinf(x):
            return default
        return x
    except Exception:
        return default


def _first(row: Dict[str, Any], keys: Iterable[str], default: Any = None) -> Any:
    for k in keys:
        if k in row and row.get(k) not in (None, ""):
            return row.get(k)
    return default


class VolatilitySurfaceBuilder:
    """Builds a live option IV surface from the current option-chain snapshot.

    The builder never fabricates static IV values. If an IV is not supplied by the
    broker/chain, it is derived from the live option mid/LTP using Black-Scholes
    inversion and the current underlying spot, strike and time-to-expiry.
    """

    def __init__(self, risk_free_rate: float = 0.065, min_quality: float = 35.0) -> None:
        self.risk_free_rate = float(risk_free_rate or 0.065)
        self.min_quality = float(min_quality or 35.0)

    def build(self, chain: Any, expiries: Optional[Dict[str, List[Dict[str, Any]]]] = None) -> List[ExpiryVolSurface]:
        instrument = str(getattr(chain, "instrument", "UNKNOWN"))
        spot = _num(getattr(chain, "spot_price", 0.0))
        if spot <= 0:
            return []
        expiry_map: Dict[str, List[Dict[str, Any]]] = {}
        if expiries:
            expiry_map = {str(k): list(v or []) for k, v in expiries.items()}
        else:
            expiry = str(getattr(chain, "expiry", "NEAREST"))
            expiry_map[expiry] = list(getattr(chain, "strikes", []) or [])
        surfaces: List[ExpiryVolSurface] = []
        for expiry, rows in sorted(expiry_map.items(), key=lambda kv: self._dte_days(kv[0])):
            points = self._points_for_expiry(instrument, expiry, spot, rows)
            surfaces.append(self._surface_from_points(instrument, expiry, spot, points))
        return surfaces

    def _points_for_expiry(self, instrument: str, expiry: str, spot: float, rows: List[Dict[str, Any]]) -> List[VolatilityPoint]:
        out: List[VolatilityPoint] = []
        dte = max(self._dte_days(expiry), 0.05)
        t = dte / 365.0
        for row in rows:
            strike = _num(row.get("strike"))
            if strike <= 0:
                continue
            for opt, prefix in (("CE", "ce"), ("PE", "pe")):
                ltp = _num(_first(row, [f"{prefix}_ltp", f"{prefix}_last_price", f"{prefix}_close", f"{prefix}_mid", "ltp", "close"]))
                bid = _num(_first(row, [f"{prefix}_bid", f"{prefix}_best_bid", "bid"]))
                ask = _num(_first(row, [f"{prefix}_ask", f"{prefix}_best_ask", "ask"]))
                if ltp <= 0 and bid > 0 and ask > 0:
                    ltp = (bid + ask) / 2.0
                mid = (bid + ask) / 2.0 if bid > 0 and ask >= bid else ltp
                raw_iv = _num(_first(row, [f"{prefix}_iv", "iv"]), 0.0)
                iv = raw_iv / 100.0 if raw_iv > 3.0 else raw_iv
                warnings: List[str] = []
                if iv <= 0 and mid > 0:
                    iv = implied_volatility(mid, spot, strike, t, self.risk_free_rate, opt) or 0.0
                    if iv <= 0:
                        warnings.append("IV_UNAVAILABLE_AND_SOLVE_FAILED")
                    else:
                        warnings.append("IV_DERIVED_FROM_LIVE_PRICE")
                if iv <= 0:
                    continue
                g = greeks(spot, strike, t, self.risk_free_rate, iv, opt)
                oi = _num(_first(row, [f"{prefix}_oi", "oi"]))
                volume = _num(_first(row, [f"{prefix}_volume", "volume"]))
                spread_pct = ((ask - bid) / mid * 100.0) if mid > 0 and ask >= bid > 0 else None
                quality = self._quality(mid=mid, spread_pct=spread_pct, oi=oi, volume=volume, iv=iv, warnings=warnings)
                out.append(VolatilityPoint(
                    instrument=instrument, expiry=expiry, strike=strike, option_type=opt, ltp=round(ltp, 4), bid=round(bid, 4), ask=round(ask, 4),
                    mid=round(mid, 4), oi=round(oi, 2), volume=round(volume, 2), iv=round(iv, 6), delta=round(g["delta"], 6),
                    gamma=round(g["gamma"], 8), theta=round(g["theta"], 6), vega=round(g["vega"], 6),
                    moneyness_pct=round((strike / spot - 1.0) * 100.0, 4), spread_pct=round(spread_pct, 4) if spread_pct is not None else None,
                    quality_score=round(quality, 2), warnings=warnings,
                ))
        return out

    def _surface_from_points(self, instrument: str, expiry: str, spot: float, points: List[VolatilityPoint]) -> ExpiryVolSurface:
        dte = self._dte_days(expiry)
        liquid = [p for p in points if p.quality_score >= self.min_quality and p.iv and p.iv > 0]
        if not liquid:
            return ExpiryVolSurface(instrument, expiry, spot, spot, dte, None, None, warnings=["NO_LIQUID_IV_POINTS"], points_used=0, liquid_points=0, quality_score=0.0)
        atm_strike = min({p.strike for p in liquid}, key=lambda k: abs(k - spot), default=None)
        atm_points = [p for p in liquid if p.strike == atm_strike]
        atm_iv = median([float(p.iv or 0.0) for p in atm_points if p.iv]) if atm_points else median([float(p.iv or 0.0) for p in liquid])
        put_5 = self._nearest_iv(liquid, spot * 0.95, "PE")
        call_5 = self._nearest_iv(liquid, spot * 1.05, "CE")
        put_skew = (put_5 - atm_iv) if put_5 is not None and atm_iv else None
        call_skew = (call_5 - atm_iv) if call_5 is not None and atm_iv else None
        rr25 = self._delta_iv(liquid, 0.25, "CE")
        rr25_put = self._delta_iv(liquid, -0.25, "PE")
        rr_25 = (rr25 - rr25_put) if rr25 is not None and rr25_put is not None else None
        fly_25 = ((rr25 + rr25_put) / 2.0 - atm_iv) if rr25 is not None and rr25_put is not None else None
        xs = [p.moneyness_pct for p in liquid if abs(p.moneyness_pct) <= 10]
        ys = [float(p.iv or 0.0) for p in liquid if abs(p.moneyness_pct) <= 10]
        slope = self._linear_slope(xs, ys) if len(xs) >= 3 else None
        em = spot * atm_iv * math.sqrt(max(dte, 0.05) / 365.0) if atm_iv else None
        q = sum(p.quality_score for p in liquid) / len(liquid)
        warnings: List[str] = []
        if len(liquid) < 8:
            warnings.append("LOW_SURFACE_SAMPLE")
        if any("IV_DERIVED_FROM_LIVE_PRICE" in p.warnings for p in liquid):
            warnings.append("SOME_IV_DERIVED_FROM_PRICE")
        return ExpiryVolSurface(
            instrument=instrument, expiry=expiry, spot=spot, forward=spot, dte_days=round(dte, 4), atm_strike=atm_strike,
            atm_iv=round(atm_iv, 6), atm_iv_source="BROKER_IV_OR_PRICE_IMPLIED", put_skew_5pct=round(put_skew, 6) if put_skew is not None else None,
            call_skew_5pct=round(call_skew, 6) if call_skew is not None else None, rr_25_delta=round(rr_25, 6) if rr_25 is not None else None,
            butterfly_25_delta=round(fly_25, 6) if fly_25 is not None else None, skew_slope=round(slope, 8) if slope is not None else None,
            wing_richness=round(max(abs(put_skew or 0.0), abs(call_skew or 0.0)), 6), expected_move_1sigma=round(em, 2) if em else None,
            expected_move_low=round(spot - em, 2) if em else None, expected_move_high=round(spot + em, 2) if em else None,
            quality_score=round(q, 2), points_used=len(points), liquid_points=len(liquid), warnings=warnings,
            surface_points=[p.to_dict() for p in sorted(liquid, key=lambda p: (p.strike, p.option_type))[:200]],
        )

    def _dte_days(self, expiry: str) -> float:
        try:
            s = str(expiry)[:10]
            exp = datetime.fromisoformat(s).date()
            return max(0.05, (exp - date.today()).days + 0.35)
        except Exception:
            return 7.0

    def _quality(self, *, mid: float, spread_pct: Optional[float], oi: float, volume: float, iv: float, warnings: List[str]) -> float:
        q = 100.0
        if mid <= 0: q -= 40
        if spread_pct is None: q -= 20
        elif spread_pct > 5.0: q -= min(45, spread_pct * 4)
        elif spread_pct > 2.0: q -= 8
        if oi <= 0: q -= 14
        if volume <= 0: q -= 8
        if iv < 0.03 or iv > 2.5: q -= 30
        if "IV_DERIVED_FROM_LIVE_PRICE" in warnings: q -= 4
        return max(0.0, min(100.0, q))

    def _nearest_iv(self, points: List[VolatilityPoint], target: float, opt: str) -> Optional[float]:
        candidates = [p for p in points if p.option_type == opt and p.iv]
        if not candidates:
            return None
        return float(min(candidates, key=lambda p: abs(p.strike - target)).iv or 0.0)

    def _delta_iv(self, points: List[VolatilityPoint], target_delta: float, opt: str) -> Optional[float]:
        candidates = [p for p in points if p.option_type == opt and p.iv and p.delta is not None]
        if not candidates:
            return None
        return float(min(candidates, key=lambda p: abs(float(p.delta or 0.0) - target_delta)).iv or 0.0)

    @staticmethod
    def _linear_slope(xs: List[float], ys: List[float]) -> Optional[float]:
        if len(xs) != len(ys) or len(xs) < 2:
            return None
        mx = sum(xs)/len(xs); my = sum(ys)/len(ys)
        den = sum((x-mx)**2 for x in xs)
        if den <= 0:
            return None
        return sum((x-mx)*(y-my) for x,y in zip(xs,ys))/den
