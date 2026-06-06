from __future__ import annotations

import math
from typing import Optional

SQRT_2PI = math.sqrt(2.0 * math.pi)


def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT_2PI


def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def _safe_t(t: float) -> float:
    return max(float(t or 0.0), 1.0 / (365.0 * 24.0))


def option_price(spot: float, strike: float, t: float, r: float, sigma: float, option_type: str, q: float = 0.0) -> float:
    spot = float(spot or 0.0); strike = float(strike or 0.0); sigma = float(sigma or 0.0)
    if spot <= 0 or strike <= 0 or sigma <= 0:
        return max(0.0, spot - strike) if str(option_type).upper() == "CE" else max(0.0, strike - spot)
    t = _safe_t(t)
    d1 = (math.log(spot / strike) + (r - q + 0.5 * sigma * sigma) * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    if str(option_type).upper() == "PE":
        return strike * math.exp(-r * t) * norm_cdf(-d2) - spot * math.exp(-q * t) * norm_cdf(-d1)
    return spot * math.exp(-q * t) * norm_cdf(d1) - strike * math.exp(-r * t) * norm_cdf(d2)


def implied_volatility(price: float, spot: float, strike: float, t: float, r: float, option_type: str, q: float = 0.0, lo: float = 0.01, hi: float = 3.0) -> Optional[float]:
    price = float(price or 0.0); spot = float(spot or 0.0); strike = float(strike or 0.0)
    if price <= 0 or spot <= 0 or strike <= 0:
        return None
    opt = str(option_type).upper()
    intrinsic = max(0.0, spot - strike) if opt == "CE" else max(0.0, strike - spot)
    # Intraday snapshots often have microstructure noise. Permit tiny discount but reject impossible prices.
    if price < intrinsic * 0.985:
        return None
    low_price = option_price(spot, strike, t, r, lo, opt, q)
    high_price = option_price(spot, strike, t, r, hi, opt, q)
    if price <= low_price:
        return lo
    if price >= high_price:
        return hi
    for _ in range(80):
        mid = (lo + hi) / 2.0
        mid_price = option_price(spot, strike, t, r, mid, opt, q)
        if abs(mid_price - price) < 0.002:
            return mid
        if mid_price < price:
            lo = mid
        else:
            hi = mid
    return (lo + hi) / 2.0


def greeks(spot: float, strike: float, t: float, r: float, sigma: float, option_type: str, q: float = 0.0) -> dict:
    spot = float(spot or 0.0); strike = float(strike or 0.0); sigma = float(sigma or 0.0)
    if spot <= 0 or strike <= 0 or sigma <= 0:
        return {"delta": 0.0, "gamma": 0.0, "theta": 0.0, "vega": 0.0}
    t = _safe_t(t)
    d1 = (math.log(spot / strike) + (r - q + 0.5 * sigma * sigma) * t) / (sigma * math.sqrt(t))
    d2 = d1 - sigma * math.sqrt(t)
    opt = str(option_type).upper()
    if opt == "PE":
        delta = math.exp(-q * t) * (norm_cdf(d1) - 1.0)
        theta = (-spot * math.exp(-q*t) * norm_pdf(d1) * sigma / (2 * math.sqrt(t)) + q * spot * math.exp(-q*t) * norm_cdf(-d1) - r * strike * math.exp(-r*t) * norm_cdf(-d2)) / 365.0
    else:
        delta = math.exp(-q * t) * norm_cdf(d1)
        theta = (-spot * math.exp(-q*t) * norm_pdf(d1) * sigma / (2 * math.sqrt(t)) - q * spot * math.exp(-q*t) * norm_cdf(d1) - r * strike * math.exp(-r*t) * norm_cdf(d2)) / 365.0
    gamma = math.exp(-q*t) * norm_pdf(d1) / (spot * sigma * math.sqrt(t))
    vega = spot * math.exp(-q*t) * norm_pdf(d1) * math.sqrt(t) / 100.0
    return {"delta": delta, "gamma": gamma, "theta": theta, "vega": vega}
