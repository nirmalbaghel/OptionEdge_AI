from datetime import datetime, timedelta

from optionedge_ai.contracts.enums import MarketRegime
from optionedge_ai.contracts.models import OptionChainSnapshot, RegimeSnapshot, StrategyCandidate
from optionedge_ai.strategies.strategy_registry import StrategyRegistry
from optionedge_ai.strategies.strategy_factory_engine import StrategyFactoryEngine


def _chain(direction="BULLISH", next_expiry=True):
    spot = 24000.0
    strikes = []
    for k in range(23600, 24450, 50):
        dist = abs(k - spot)
        base = max(2.0, 100.0 - dist / 10.0)
        strikes.append({
            "strike": float(k),
            "ce_bid": max(0.5, base - 1), "ce_ask": base + 1, "ce_ltp": base,
            "pe_bid": max(0.5, base - 1), "pe_ask": base + 1, "pe_ltp": base,
            "ce_oi": 200000, "pe_oi": 200000,
            "ce_quality": 86, "pe_quality": 86, "quality": 86,
            "ce_iv": 0.18, "pe_iv": 0.19,
        })
    meta = {"chart_direction": direction, "market_prediction": {"premium_decay_risk": "LOW"}, "margin_safe": True}
    if next_expiry:
        meta["next_expiry"] = (datetime.now() + timedelta(days=14)).date().isoformat()
    return OptionChainSnapshot(datetime.now(), "NIFTY", (datetime.now()+timedelta(days=7)).date().isoformat(), spot, strikes, liquidity_score=88, spread_score=84, oi_score=80, atm_strike=spot, max_pain=spot, metadata=meta)


def _regime(name):
    return RegimeSnapshot(datetime.now(), name, 85, 80, 20, 40, 10)


def test_strategy_factory_has_dedicated_engines_for_registry_profiles():
    factory = StrategyFactoryEngine({"strategy_factory.enabled": True})
    registry = StrategyRegistry()
    missing = [p.name for p in registry.all() if not factory.engine_for(p.name)]
    assert not missing
    assert len(factory.strategy_names()) >= 20


def test_strategy_factory_builds_real_complex_structures_without_basic_spread_substitution():
    factory = StrategyFactoryEngine({"strategy_factory.enabled": True})
    profiles = {p.name: p for p in StrategyRegistry().all()}
    chain = _chain()
    ratio = factory.build_structure(profiles["ratio_spread"], chain, 65)
    assert ratio and len(ratio.legs) == 2
    assert any(l.quantity == 130 for l in ratio.legs)
    back = factory.build_structure(profiles["backspread"], chain, 65)
    assert back and len(back.legs) == 2
    assert any(l.quantity == 130 and l.transaction.value == "BUY" for l in back.legs)
    cal = factory.build_structure(profiles["calendar_spread"], chain, 65)
    assert cal and len({l.expiry for l in cal.legs}) == 2
    condor = factory.build_structure(profiles["iron_condor"], chain, 65)
    assert condor and len(condor.legs) == 4


def test_strategy_factory_blocks_calendar_when_far_expiry_missing():
    factory = StrategyFactoryEngine({"strategy_factory.enabled": True})
    profile = {p.name: p for p in StrategyRegistry().all()}["calendar_spread"]
    ev = factory.evaluate_candidate(profile, regime=_regime(MarketRegime.SIDEWAYS), chain=_chain(next_expiry=False), volatility_report=None, chart=None, prediction={}, mode="PAPER")
    assert not ev.approved
    assert any("Far/next expiry" in x for x in ev.blockers)


def test_strategy_factory_governance_attaches_dashboard_fields():
    factory = StrategyFactoryEngine({"strategy_factory.enabled": True})
    profile = {p.name: p for p in StrategyRegistry().all()}["bull_call_spread"]
    candidates = [StrategyCandidate(profile, 80, [])]
    out = factory.apply_governance(candidates, regime=_regime(MarketRegime.TREND_UP), chain=_chain("BULLISH"), mode="PAPER")
    c = out[0]
    assert "strategy_factory_score" in c.score_breakdown
    assert c.score_breakdown["strategy_factory_structure"] == "VERTICAL_DEBIT_SPREAD"
