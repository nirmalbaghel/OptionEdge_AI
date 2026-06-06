from optionedge_ai.intelligence.advanced_context import VIXRegimeEngine


def test_missing_vix_is_insufficient_and_not_faked():
    res = VIXRegimeEngine().evaluate(vix_context={}, iv_context={})
    assert res.vix_regime == "INSUFFICIENT_DATA"
    assert res.india_vix_value is None
    assert res.data_quality == "INSUFFICIENT"


def test_vix_regimes_spike_cooldown_and_divergence():
    engine = VIXRegimeEngine()
    high = engine.evaluate(vix_context={"india_vix": 26, "india_vix_status": "PUBLISHED", "vix_source_reliability": 90, "previous_vix": 22}, iv_context={"atm_iv": 12})
    assert high.vix_regime == "EXTREME_VOL"
    assert high.vix_spike_status == "VIX_SPIKE"
    assert high.iv_vs_vix_divergence == "DIVERGENCE"
    assert high.vix_decision_impact in {"WAIT", "BLOCK"}
    cool = engine.evaluate(vix_context={"india_vix": 14, "india_vix_status": "PUBLISHED", "vix_source_reliability": 90, "previous_vix": 16}, iv_context={"atm_iv": 15})
    assert cool.vix_cooldown_status == "VIX_COOLDOWN"
    assert cool.vix_regime == "NORMAL_VOL"
