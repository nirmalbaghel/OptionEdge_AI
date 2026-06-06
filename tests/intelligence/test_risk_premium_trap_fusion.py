from optionedge_ai.intelligence.risk_premium import PremiumTrapFusionEngine


def test_premium_trap_blocks_expensive_illiquid_theta_premium_with_poor_zone_rr():
    result = PremiumTrapFusionEngine().evaluate(
        premium={
            "premium": 120,
            "expected_move": 180,
            "bid_ask_spread_pct": 8.5,
            "liquidity_score": 35,
            "theta_decay_score": 84,
            "iv_rank": 76,
        },
        zone={"zone_rr": 0.85, "price_location": "AT_SUPPLY", "zone_strength": 80},
        order_flow={"volume_climax_status": "CLIMAX"},
        trap={"trap_decision_impact": "BLOCK"},
        strategy_name="bull_call_spread",
    )
    assert result.premium_trap_status == "PREMIUM_TRAP_BLOCK"
    assert result.premium_decision_impact == "BLOCK"
    assert result.theta_decay_risk == "HIGH"
    assert result.iv_crush_risk == "HIGH"
    assert result.rr_to_next_zone_risk == "POOR_RR_TO_NEXT_ZONE"


def test_premium_missing_truth_is_insufficient_not_fake_ok():
    result = PremiumTrapFusionEngine().evaluate(premium=None, zone={}, order_flow={}, trap={})
    assert result.data_quality == "INSUFFICIENT"
    assert result.premium_decision_impact == "WAIT"
    assert "missing" in result.premium_trap_explanation[0].lower()


def test_premium_trap_wait_when_only_one_risk_dimension_is_weak():
    result = PremiumTrapFusionEngine().evaluate(
        premium={"premium": 65, "expected_move": 170, "bid_ask_spread_pct": 2.5, "liquidity_score": 72, "theta_decay_score": 62, "iv_rank": 50},
        zone={"zone_rr": 1.25},
        strategy_name="bull_call_spread",
    )
    assert result.premium_decision_impact in {"NEUTRAL", "REDUCE", "WAIT"}
    assert result.premium_trap_status != "PREMIUM_TRAP_BLOCK"
