from datetime import date
from optionedge_ai.intelligence.risk_premium import ExpiryRiskGovernanceEngine


def test_same_day_debit_expiry_blocks_when_move_potential_is_weak():
    result = ExpiryRiskGovernanceEngine().evaluate(
        expiry_context={"days_to_expiry": 0},
        premium={"premium": 100, "movement_potential": 200, "premium_decay_risk": "HIGH"},
        strategy_name="bull_call_spread",
    )
    assert result.same_day_expiry_risk == "SAME_DAY_OR_LAST_SESSION"
    assert result.expiry_decision_impact == "BLOCK"


def test_max_pain_used_only_when_published():
    unpublished = ExpiryRiskGovernanceEngine().evaluate(expiry_context={"days_to_expiry": 3}, premium={}, strategy_name="bull_call_spread")
    assert unpublished.max_pain_context == "UNPUBLISHED_NOT_USED"
    published = ExpiryRiskGovernanceEngine().evaluate(expiry_context={"days_to_expiry": 1, "max_pain": 22500, "spot": 22620}, premium={}, strategy_name="bull_call_spread")
    assert published.max_pain_context.startswith("PUBLISHED_MAX_PAIN")


def test_expiry_adjustment_risk_waits_or_blocks():
    result = ExpiryRiskGovernanceEngine().evaluate(expiry_context={"days_to_expiry": 1}, premium={}, oi_flow={"expiry_adjustment_risk": "HIGH"}, strategy_name="bear_put_spread")
    assert result.expiry_decision_impact in {"WAIT", "REDUCE", "BLOCK"}
