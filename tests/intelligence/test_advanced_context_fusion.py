from optionedge_ai.intelligence.advanced_context import AdvancedContextFusionEngine


def test_optional_max_pain_missing_does_not_block_good_trade():
    res = AdvancedContextFusionEngine().evaluate(
        order_flow={"order_flow_decision_impact":"BOOST"},
        max_pain={"max_pain_status":"UNPUBLISHED", "data_quality":"INSUFFICIENT"},
        vix={"vix_decision_impact":"NEUTRAL", "data_quality":"OK"},
        volatility={"volatility_decision_impact":"BOOST", "data_quality":"OK"},
        trap={"trap_decision_impact":"NEUTRAL"}, premium_risk={"premium_decision_impact":"NEUTRAL"}, expiry_risk={"expiry_decision_impact":"NEUTRAL"}, strategy_risk={"strategy_risk_decision_impact":"NEUTRAL"}, intraday={}
    )
    assert res.advanced_context_decision_impact in {"BOOST", "NEUTRAL"}
    assert res.advanced_context_data_quality == "PARTIAL"


def test_aligned_risks_block_or_reduce_context():
    res = AdvancedContextFusionEngine().evaluate(
        premium_risk={"premium_decision_impact":"BLOCK"}, expiry_risk={"expiry_decision_impact":"WAIT"}, trap={"trap_decision_impact":"WAIT"},
        vix={"vix_decision_impact":"WAIT", "vix_spike_status":"VIX_SPIKE"}, volatility={"volatility_decision_impact":"WAIT"}, strategy_risk={"strategy_risk_decision_impact":"REDUCE"}, max_pain={"max_pain_decision_impact":"NEUTRAL"}, intraday={}, order_flow={}
    )
    assert res.advanced_context_decision_impact == "BLOCK"
    assert res.advanced_context_why_rejected
