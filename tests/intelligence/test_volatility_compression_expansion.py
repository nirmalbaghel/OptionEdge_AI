from optionedge_ai.intelligence.advanced_context import VolatilityCompressionEngine


def _compressed():
    rows=[]
    price=100.0
    for i in range(10):
        rows.append({"timestamp": f"t{i}", "open": price, "high": price+0.2, "low": price-0.2, "close": price+0.05, "volume": 1000})
        price += 0.05
    return rows


def _expanding():
    rows=_compressed()
    rows[-1] = {"timestamp": "tx", "open": 100, "high": 105, "low": 99, "close": 104, "volume": 5000}
    return rows


def test_realized_and_iv_compression_creates_breakout_readiness():
    res = VolatilityCompressionEngine().evaluate(candles=_compressed(), iv_context={"iv_percentile": 12}, order_flow={"order_flow_decision_impact":"BOOST"}, trap={}, premium_risk={})
    assert res.realized_volatility_state == "COMPRESSED"
    assert res.iv_compression_status == "IV_COMPRESSION"
    assert res.breakout_readiness == "READY"
    assert res.volatility_decision_impact == "BOOST"


def test_expansion_with_trap_flags_fake_breakout_risk():
    res = VolatilityCompressionEngine().evaluate(candles=_expanding(), iv_context={"iv_change_pct": 12}, order_flow={"low_volume_breakout_warning":"YES"}, trap={"trap_decision_impact":"WAIT"}, premium_risk={"premium_decision_impact":"WAIT"})
    assert res.volatility_expansion_status == "VOLATILITY_EXPANSION"
    assert res.fake_breakout_volatility_risk in {"MEDIUM", "HIGH"}
    assert res.volatility_decision_impact in {"WAIT", "BLOCK"}


def test_missing_iv_does_not_fake_confidence():
    res = VolatilityCompressionEngine().evaluate(candles=_compressed(), iv_context={}, order_flow={}, trap={}, premium_risk={})
    assert res.data_quality == "PARTIAL"
    assert res.iv_compression_status == "UNKNOWN"
