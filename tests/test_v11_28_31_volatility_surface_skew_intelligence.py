from __future__ import annotations

from datetime import datetime, timedelta

from optionedge_ai.contracts.models import OptionChainSnapshot, MarketSnapshot
from optionedge_ai.volatility import VolatilityIntelligenceEngine, VolatilitySurfaceBuilder
from optionedge_ai.volatility.black_scholes import option_price


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


def _chain(spot=24000.0, iv=0.22):
    expiry = (datetime.now() + timedelta(days=7)).date().isoformat()
    rows = []
    for k in range(23500, 24550, 100):
        t = 7 / 365
        ce = option_price(spot, k, t, 0.065, iv + (0.02 if k > spot else 0.0), "CE")
        pe = option_price(spot, k, t, 0.065, iv + (0.035 if k < spot else 0.0), "PE")
        rows.append({
            "strike": float(k),
            "ce_ltp": round(ce, 2), "ce_bid": round(ce * 0.995, 2), "ce_ask": round(ce * 1.005 + 0.05, 2), "ce_oi": 100000, "ce_volume": 5000,
            "pe_ltp": round(pe, 2), "pe_bid": round(pe * 0.995, 2), "pe_ask": round(pe * 1.005 + 0.05, 2), "pe_oi": 110000, "pe_volume": 5500,
        })
    return OptionChainSnapshot(datetime.now(), "NIFTY", expiry, spot, rows, atm_strike=spot)


def test_surface_builder_derives_iv_from_live_prices_without_static_dummy_iv():
    chain = _chain()
    surfaces = VolatilitySurfaceBuilder().build(chain)
    assert surfaces
    front = surfaces[0]
    assert front.atm_iv and 0.05 < front.atm_iv < 0.60
    assert front.liquid_points >= 10
    assert front.expected_move_low < chain.spot_price < front.expected_move_high


def test_volatility_intelligence_returns_desk_grade_metrics_and_recommendation():
    settings = DummySettings({
        "volatility_intelligence.enabled": True,
        "volatility_intelligence.fail_closed": True,
        "volatility_intelligence.min_surface_quality": 30.0,
        "volatility_intelligence.min_surface_points": 6,
        "volatility_intelligence.min_iv_history_samples": 1,
    })
    chain = _chain()
    market = MarketSnapshot(datetime.now(), "NIFTY", chain.spot_price, day_open=23950, day_low=23900, day_high=24100)
    result = VolatilityIntelligenceEngine(settings).evaluate(instrument="NIFTY", market=market, chain=chain, mtf={"1m": [{"close": 23950}, {"close": 24000}, {"close": 24025}, {"close": 24010}, {"close": 24030}]})
    assert result.approved
    assert result.atm_iv > 0
    assert result.expected_move_high > result.expected_move_low
    assert result.strategy_recommendation
    assert result.surfaces


def test_volatility_intelligence_fails_closed_when_surface_missing():
    settings = DummySettings({"volatility_intelligence.enabled": True, "volatility_intelligence.fail_closed": True})
    expiry = (datetime.now() + timedelta(days=7)).date().isoformat()
    chain = OptionChainSnapshot(datetime.now(), "NIFTY", expiry, 24000.0, [], atm_strike=24000.0)
    market = MarketSnapshot(datetime.now(), "NIFTY", 24000.0)
    result = VolatilityIntelligenceEngine(settings).evaluate(instrument="NIFTY", market=market, chain=chain, mtf={})
    assert not result.approved
    assert result.status == "BLOCKED"
    assert "VOL_SURFACE" in result.primary_reason
