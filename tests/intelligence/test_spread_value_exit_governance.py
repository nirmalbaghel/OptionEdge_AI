from optionedge_ai.intelligence.risk_premium import SpreadValueExitGovernanceEngine


def test_spread_collapse_hard_exit_prevents_unexplained_hold():
    result = SpreadValueExitGovernanceEngine().evaluate(position={"entry_spread_value": 100, "current_spread_value": 15, "fill_verified": "YES", "protection_status": "VERIFIED", "price_status": "OK"})
    assert result.hard_spread_sl_status == "HIT"
    assert result.exit_decision_impact == "EXIT_ESCALATE"
    assert "HOLD is not allowed" in result.exit_escalation_reason


def test_stale_price_and_missing_protection_have_precedence():
    result = SpreadValueExitGovernanceEngine().evaluate(position={"entry_spread_value": 100, "current_spread_value": 95, "fill_verified": "YES", "protection_status": "MISSING", "price_status": "STALE_LAST_KNOWN"})
    assert result.stale_price_exit_block == "YES"
    assert result.exit_decision_impact == "EXIT_ESCALATE"
    assert "BROKER_FILL_PROTECTION" in result.broker_truth_exit_precedence


def test_healthy_spread_does_not_false_exit_when_truth_verified():
    result = SpreadValueExitGovernanceEngine().evaluate(position={"entry_spread_value": 100, "current_spread_value": 96, "fill_verified": "YES", "protection_status": "VERIFIED", "price_status": "OK"})
    assert result.spread_value_health == "HEALTHY"
    assert result.exit_decision_impact == "NEUTRAL"
