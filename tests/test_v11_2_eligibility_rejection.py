from datetime import datetime
from optionedge_ai.contracts.enums import MarketRegime, StrategyFamily
from optionedge_ai.contracts.models import StrategyProfile, RegimeSnapshot, ChartIntelligenceSnapshot, RiskRewardResult
from optionedge_ai.decisioning.strategy_eligibility import StrategyEligibilityGate
from optionedge_ai.decisioning.rejection_classifier import RejectionClassifier


def test_short_straddle_rejected_before_scoring_in_trend():
    gate = StrategyEligibilityGate()
    profile = StrategyProfile(
        name="delta_neutral_short_straddle",
        family=StrategyFamily.VOLATILITY_SELLING,
        best_regimes=[MarketRegime.SIDEWAYS],
        avoid_regimes=[MarketRegime.BREAKOUT],
        risk_type="UNDEFINED_RISK",
        description="test",
    )
    regime = RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 80, 90, 20, 40, 10)
    result = gate.evaluate(profile, regime, ChartIntelligenceSnapshot(datetime.now(), "NIFTY", final_direction="BULLISH", confidence=75, breakout_score=70))
    assert result.status == "REJECTED_BEFORE_SCORING"
    assert result.primary_reason == "REGIME_STRATEGY_MISMATCH"


def test_bullish_strategy_rejected_against_bearish_chart():
    gate = StrategyEligibilityGate()
    profile = StrategyProfile(
        name="bull_call_spread",
        family=StrategyFamily.DIRECTIONAL_SPREADS,
        best_regimes=[MarketRegime.TREND_UP],
        avoid_regimes=[MarketRegime.TREND_DOWN],
        risk_type="DEFINED_RISK",
        description="test",
    )
    regime = RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 75, 85, 30, 40, 20)
    chart = ChartIntelligenceSnapshot(datetime.now(), "BANKNIFTY", final_direction="BEARISH", chart_score=74, confidence=74, approved=True)
    result = gate.evaluate(profile, regime, chart)
    assert result.status == "REJECTED_BEFORE_SCORING"
    assert result.primary_reason == "CHART_STRATEGY_CONFLICT"


def test_rejection_classifier_splits_rr_reasons():
    rr = RiskRewardResult(1000, 900, 1.1, [], 0.2, -50, False, "bad", net_expected_value=-50)
    cls = RejectionClassifier().classify(["Net RR rejected"], rr)
    assert cls.primary in {"LOW_RR", "LOW_POP", "NEGATIVE_EV"}
    assert "LOW_POP" in [cls.primary] + cls.secondary
    assert "NEGATIVE_EV" in [cls.primary] + cls.secondary
