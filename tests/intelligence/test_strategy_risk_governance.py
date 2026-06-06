from optionedge_ai.intelligence.risk_premium import StrategyRiskGovernanceEngine


def test_block_short_premium_on_small_capital_without_margin_truth():
    result = StrategyRiskGovernanceEngine().evaluate(
        strategy={"strategy": "iron_condor"},
        capital={"available_capital": 200000, "small_capital_mode": True},
        risk_truth={"max_loss": 7000},
    )
    assert result.strategy_risk_decision_impact == "BLOCK"
    assert result.short_premium_restriction == "SHORT_PREMIUM_REVIEW_REQUIRED"


def test_require_max_loss_truth_waits_for_unknown_defined_risk():
    result = StrategyRiskGovernanceEngine().evaluate(strategy={"strategy": "bull_call_spread"}, capital={"available_capital": 200000}, risk_truth={})
    assert result.strategy_risk_decision_impact == "WAIT"
    assert result.max_loss_truth_status == "MISSING"


def test_safe_defined_risk_debit_trade_not_blocked_when_truth_verified():
    result = StrategyRiskGovernanceEngine().evaluate(strategy={"strategy": "bull_call_spread", "max_loss": 1200}, capital={"available_capital": 200000}, risk_truth={"max_loss": 1200, "max_loss_truth_status": "VERIFIED"})
    assert result.strategy_risk_decision_impact == "NEUTRAL"
