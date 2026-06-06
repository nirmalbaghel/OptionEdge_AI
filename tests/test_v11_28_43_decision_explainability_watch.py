from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg, StrikeSelectionResult, RiskRewardResult
from optionedge_ai.execution.spread_leg_validator import SpreadLegValidator
from optionedge_ai.quant.pop_ev_audit import PopEvReliabilityAuditor
from optionedge_ai.decisioning.rejection_classifier import RejectionClassifier
from optionedge_ai.decisioning.trade_setup_watch import TradeSetupWatchEngine


def test_duplicate_opposite_same_contract_is_blocked_before_pop_ev():
    leg1 = OptionLeg("BANKNIFTY", "2026-06-26", 54000, OptionType.PE, TransactionType.SELL, 35, 100.0, tradingsymbol="BANKNIFTY26JUN54000PE")
    leg2 = OptionLeg("BANKNIFTY", "2026-06-26", 54000, OptionType.PE, TransactionType.BUY, 35, 100.0, tradingsymbol="BANKNIFTY26JUN54000PE")
    strike = StrikeSelectionResult("bull_put_spread", "2026-06-26", [leg1, leg2], 80, 80, "test")
    result = SpreadLegValidator().validate(strike)
    assert not result.approved
    assert "DUPLICATE_OPPOSITE_SAME_CONTRACT_LEGS" in result.reasons
    assert result.severity == "FATAL"


def test_pop_zero_is_audit_block_when_distribution_quality_missing():
    rr = RiskRewardResult(1000, 2000, 0.8, [], 0.0, -1500, False, "low pop", net_expected_value=-1500, distribution_quality=0.0)
    audit = PopEvReliabilityAuditor().audit(rr, strategy="bull_call_spread", instrument="BANKNIFTY")
    assert not audit.approved
    assert audit.primary_reason == "POP_ZERO_REQUIRES_DATA_AUDIT"
    assert "option-chain" in audit.next_action.lower()


def test_classifier_maps_prediction_block_and_score_threshold():
    cls = RejectionClassifier().classify(["Market prediction layer returned BLOCK_NO_TRADE"])
    assert cls.primary == "MARKET_PREDICTION_BLOCK"
    assert cls.stage == "PREDICTION_GATE"
    cls2 = RejectionClassifier().classify(["Required score=71.0, actual=67.54. Strong trend continuation with protective gates passed"])
    assert cls2.primary == "SCORE_BELOW_THRESHOLD"
    assert cls2.stage == "TRADE_DECISION_INTELLIGENCE"


def test_trade_setup_watch_converts_binary_reject_to_actionable_wait_state():
    watch = TradeSetupWatchEngine().evaluate(
        instrument="NIFTY",
        strategy="debit_spread_momentum",
        final_score=95.69,
        reasons=["5m setup BULLISH conflicts with higher timeframe BEARISH"],
    )
    assert watch.watch_state == "WAIT_FOR_MTF_ALIGNMENT"
    assert watch.priority == "HIGH"
    assert "next candle" in watch.next_action.lower()

    rr = RiskRewardResult(1000, 2000, 0.85, [], 0.38, -1581, False, "negative ev", net_expected_value=-1581)
    watch2 = TradeSetupWatchEngine().evaluate(
        instrument="BANKNIFTY",
        strategy="bull_call_spread",
        final_score=93,
        reasons=["Net expected value is negative after costs/slippage: net_ev=-1581.0"],
        rr=rr,
    )
    assert watch2.watch_state == "WAIT_FOR_EV_POSITIVE"
    assert watch2.priority == "HIGH"
    assert "option pricing" in watch2.next_action.lower()
