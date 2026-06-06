from __future__ import annotations
import math
from dataclasses import dataclass
from optionedge_ai.contracts.enums import OptionType
from optionedge_ai.contracts.models import GreeksSnapshot

SQRT_2PI = math.sqrt(2 * math.pi)

def norm_pdf(x: float) -> float:
    return math.exp(-0.5 * x * x) / SQRT_2PI

def norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))

class BlackScholesEngine:
    """Black-Scholes pricing and Greeks for European index options.

    It is intentionally deterministic and dependency-light for replay mode. The engine can be
    replaced later by a volatility-surface-aware model without changing contracts.
    """
    @staticmethod
    def price(spot: float, strike: float, t_years: float, rate: float, vol: float, option_type: OptionType) -> float:
        if t_years <= 0 or vol <= 0 or spot <= 0 or strike <= 0:
            return max(0.0, spot - strike) if option_type == OptionType.CE else max(0.0, strike - spot)
        d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * t_years) / (vol * math.sqrt(t_years))
        d2 = d1 - vol * math.sqrt(t_years)
        if option_type == OptionType.CE:
            return spot * norm_cdf(d1) - strike * math.exp(-rate * t_years) * norm_cdf(d2)
        return strike * math.exp(-rate * t_years) * norm_cdf(-d2) - spot * norm_cdf(-d1)

    @staticmethod
    def greeks(spot: float, strike: float, t_years: float, rate: float, vol: float, option_type: OptionType) -> GreeksSnapshot:
        if t_years <= 0 or vol <= 0 or spot <= 0 or strike <= 0:
            return GreeksSnapshot(iv=max(vol, 0.0), delta=0, gamma=0, theta=0, vega=0, rho=0)
        sqrt_t = math.sqrt(t_years)
        d1 = (math.log(spot / strike) + (rate + 0.5 * vol * vol) * t_years) / (vol * sqrt_t)
        d2 = d1 - vol * sqrt_t
        pdf = norm_pdf(d1)
        if option_type == OptionType.CE:
            delta = norm_cdf(d1)
            theta = (-(spot * pdf * vol) / (2 * sqrt_t) - rate * strike * math.exp(-rate*t_years) * norm_cdf(d2)) / 365
            rho = strike * t_years * math.exp(-rate*t_years) * norm_cdf(d2) / 100
        else:
            delta = norm_cdf(d1) - 1
            theta = (-(spot * pdf * vol) / (2 * sqrt_t) + rate * strike * math.exp(-rate*t_years) * norm_cdf(-d2)) / 365
            rho = -strike * t_years * math.exp(-rate*t_years) * norm_cdf(-d2) / 100
        gamma = pdf / (spot * vol * sqrt_t)
        vega = spot * pdf * sqrt_t / 100
        # Lightweight approximations for advanced monitoring; refine later.
        charm = -pdf * (2 * rate * t_years - d2 * vol * sqrt_t) / (2 * t_years * vol * sqrt_t)
        vanna = pdf * (sqrt_t - d1 / vol) / 100
        return GreeksSnapshot(iv=vol, delta=delta, gamma=gamma, theta=theta, vega=vega, rho=rho, charm=charm, vanna=vanna)
