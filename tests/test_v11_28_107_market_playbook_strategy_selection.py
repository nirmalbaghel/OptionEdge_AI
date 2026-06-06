from datetime import datetime
from types import SimpleNamespace

import pytest

from optionedge_ai.contracts.enums import MarketRegime, StrategyFamily
from optionedge_ai.contracts.models import StrategyProfile, StrategyCandidate, RegimeSnapshot, ChartIntelligenceSnapshot
from optionedge_ai.intelligence.market_playbook_matrix import (
    MarketPlaybookClassifier,
    MarketPlaybookInput,
    StrategyPlaybookMatrix,
    PlaybookStrategySelector,
)
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


def _candidate(name, score=70.0, family=StrategyFamily.DIRECTIONAL_SPREADS, risk_type="DEFINED_RISK"):
    return StrategyCandidate(StrategyProfile(name, family, [MarketRegime.SIDEWAYS], [], risk_type, name), score, [])


def _pipeline():
    p = DecisionPipeline.__new__(DecisionPipeline)
    p.settings = DummySettings({})
    p.market_playbook_classifier = MarketPlaybookClassifier()
    p.strategy_playbook_matrix = p.market_playbook_classifier.matrix
    p.playbook_strategy_selector = PlaybookStrategySelector(p.strategy_playbook_matrix)
    return p


def test_all_required_playbooks_are_defined_with_mandatory_fields():
    matrix = StrategyPlaybookMatrix()
    required = {
        "BULLISH_TREND_CONTINUATION", "BEARISH_TREND_CONTINUATION", "GAP_UP_CONTINUATION",
        "GAP_DOWN_CONTINUATION", "GAP_UP_FADE", "GAP_DOWN_FADE", "OPENING_RANGE_BREAKOUT_BULLISH",
        "OPENING_RANGE_BREAKOUT_BEARISH", "OPENING_RANGE_FAILED_BREAKOUT", "SIDEWAYS_LOW_VOL_RANGE",
        "SIDEWAYS_HIGH_IV_RANGE", "LUNCH_CHOP_NO_TRADE", "POST_LUNCH_TREND_RESUMPTION",
        "HIGH_VOL_BULLISH_DIRECTIONAL", "HIGH_VOL_BEARISH_DIRECTIONAL", "EVENT_RISK_WAIT",
        "EXPIRY_GAMMA_RISK", "PREMIUM_DECAY_TRAP", "OI_SHIFT_BREAKOUT", "FAKEOUT_REVERSAL",
        "NO_TRADE_UNSAFE_MARKET", "UNKNOWN_MARKET_PLAYBOOK",
    }
    assert set(matrix.ids()) == required
    for pb in matrix.all():
        assert pb.playbook_id
        assert pb.playbook_name
        assert pb.market_bias in {"BULLISH", "BEARISH", "NEUTRAL", "WAIT", "NO_TRADE"}
        assert pb.volatility_context in {"LOW_VOL", "NORMAL_VOL", "HIGH_VOL", "EVENT_VOL", "EXPIRY_GAMMA"}
        assert pb.dashboard_explanation
        assert pb.rejection_explanation_template
        assert isinstance(pb.preferred_strategies, tuple)
        assert isinstance(pb.blocked_strategies, tuple)
        assert isinstance(pb.hard_blocked_strategies, tuple)
        assert isinstance(pb.wait_conditions, tuple)
        assert isinstance(pb.no_trade_conditions, tuple)
        assert isinstance(pb.small_capital_rules, tuple)


@pytest.mark.parametrize("inputs, expected, preferred_first", [
    (MarketPlaybookInput(regime="TREND_UP", direction="BULLISH"), "BULLISH_TREND_CONTINUATION", "bull_call_spread"),
    (MarketPlaybookInput(regime="TREND_DOWN", direction="BEARISH"), "BEARISH_TREND_CONTINUATION", "bear_put_spread"),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="NEUTRAL", gap_type="GAP_UP", opening_range_status="HOLDING"), "GAP_UP_CONTINUATION", "bull_call_spread"),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="NEUTRAL", gap_type="GAP_DOWN", opening_range_status="HOLDING"), "GAP_DOWN_CONTINUATION", "bear_put_spread"),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="BEARISH", gap_type="GAP_UP", opening_range_status="FAILED_BREAKOUT"), "OPENING_RANGE_FAILED_BREAKOUT", None),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="BULLISH", gap_type="GAP_DOWN", opening_range_status="FAILED_BREAKOUT"), "OPENING_RANGE_FAILED_BREAKOUT", None),
    (MarketPlaybookInput(regime="BREAKOUT", direction="BULLISH", opening_range_status="BREAKOUT"), "OPENING_RANGE_BREAKOUT_BULLISH", "bull_call_spread"),
    (MarketPlaybookInput(regime="BREAKOUT", direction="BEARISH", opening_range_status="BREAKOUT"), "OPENING_RANGE_BREAKOUT_BEARISH", "bear_put_spread"),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="NEUTRAL", opening_range_status="FAILED_BREAKOUT"), "OPENING_RANGE_FAILED_BREAKOUT", None),
    (MarketPlaybookInput(regime="LOW_VOL", direction="NEUTRAL"), "SIDEWAYS_LOW_VOL_RANGE", "iron_condor"),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="NEUTRAL", iv_state="HIGH_VOL"), "SIDEWAYS_HIGH_IV_RANGE", "iron_condor"),
    (MarketPlaybookInput(regime="CHOPPY", direction="NEUTRAL", time_segment="LUNCH_CHOP"), "LUNCH_CHOP_NO_TRADE", None),
    (MarketPlaybookInput(regime="TREND_UP", direction="BULLISH", time_segment="POST_LUNCH"), "POST_LUNCH_TREND_RESUMPTION", "debit_spread_momentum"),
    (MarketPlaybookInput(regime="HIGH_VOL", direction="BULLISH"), "HIGH_VOL_BULLISH_DIRECTIONAL", "bull_call_spread"),
    (MarketPlaybookInput(regime="HIGH_VOL", direction="BEARISH"), "HIGH_VOL_BEARISH_DIRECTIONAL", "bear_put_spread"),
    (MarketPlaybookInput(regime="EVENT_RISK", direction="NEUTRAL"), "EVENT_RISK_WAIT", None),
    (MarketPlaybookInput(regime="EXPIRY_GAMMA", direction="NEUTRAL"), "EXPIRY_GAMMA_RISK", None),
    (MarketPlaybookInput(regime="HIGH_VOL", direction="BULLISH", expiry_risk="SAME_DAY", premium_risk="HIGH"), "PREMIUM_DECAY_TRAP", None),
    (MarketPlaybookInput(regime="SIDEWAYS", direction="BULLISH", oi_flow_state="BULLISH_SHIFT"), "OI_SHIFT_BREAKOUT", "bull_call_spread"),
    (MarketPlaybookInput(regime="BREAKOUT", direction="BEARISH", fakeout_risk="HIGH"), "FAKEOUT_REVERSAL", None),
    (MarketPlaybookInput(regime="NO_TRADE", direction="NEUTRAL", data_truth_status="UNSAFE"), "NO_TRADE_UNSAFE_MARKET", None),
    (MarketPlaybookInput(regime="RANDOM", direction="NEUTRAL"), "UNKNOWN_MARKET_PLAYBOOK", None),
])
def test_scenario_regression_selects_expected_playbook(inputs, expected, preferred_first):
    clf = MarketPlaybookClassifier()
    decision = clf.classify(inputs)
    assert decision.playbook_id == expected
    assert decision.selected_playbook.dashboard_explanation
    if preferred_first:
        assert decision.selected_playbook.preferred_strategies[0] == preferred_first


def test_playbook_selector_prioritizes_preferred_and_blocks_gamma_scalping():
    clf = MarketPlaybookClassifier()
    decision = clf.classify(MarketPlaybookInput(regime="HIGH_VOL", direction="BEARISH"))
    candidates = [
        _candidate("gamma_scalping", 98, StrategyFamily.VOLATILITY_BUYING, "DYNAMIC_HEDGE"),
        _candidate("bear_put_spread", 70),
        _candidate("debit_spread_momentum", 69),
        _candidate("bull_call_spread", 75),
    ]
    out = PlaybookStrategySelector(clf.matrix).apply(candidates, decision)
    by_name = {c.profile.name: c for c in out}
    assert out[0].profile.name == "bear_put_spread"
    assert by_name["bear_put_spread"].score_breakdown["playbook_preferred"] is True
    assert by_name["gamma_scalping"].eligibility_status == "REJECTED_BEFORE_SCORING"
    assert by_name["gamma_scalping"].primary_reject_reason in {"PLAYBOOK_HARD_BLOCKED_STRATEGY", "PLAYBOOK_BLOCKED_STRATEGY"}


def test_decision_pipeline_rejection_matrix_contains_playbook_fields():
    p = _pipeline()
    regime = RegimeSnapshot(datetime.now(), MarketRegime.HIGH_VOL, 80, 30, 10, 90, 20, time_segment="MORNING")
    chart = ChartIntelligenceSnapshot(datetime.now(), "NIFTY", final_direction="BEARISH", chart_score=78)
    playbook = p.market_playbook_classifier.classify(MarketPlaybookInput(regime="HIGH_VOL", direction="BEARISH"))
    candidates = [
        _candidate("bear_put_spread", 71),
        _candidate("gamma_scalping", 95, StrategyFamily.VOLATILITY_BUYING, "DYNAMIC_HEDGE"),
    ]
    candidates = p.playbook_strategy_selector.apply(candidates, playbook)
    candidates = p._apply_executable_strategy_universe(candidates, regime=regime, chart=chart, mode="PAPER", playbook_decision=playbook)
    matrix = p._strategy_rejection_matrix(candidates, regime=regime, chart=chart, playbook_decision=playbook)
    row = {r["strategy_name"]: r for r in matrix}
    assert row["bear_put_spread"]["playbook_id"] == "HIGH_VOL_BEARISH_DIRECTIONAL"
    assert row["bear_put_spread"]["playbook_preferred"] is True
    assert row["gamma_scalping"]["playbook_hard_blocked"] is True
    assert row["gamma_scalping"]["final_reject_code"] in {"DYNAMIC_HEDGE_RUNTIME_NOT_READY", "PLAYBOOK_HARD_BLOCKED_STRATEGY"}


def test_from_runtime_populates_dashboard_playbook_payload():
    clf = MarketPlaybookClassifier()
    regime = RegimeSnapshot(datetime.now(), MarketRegime.HIGH_VOL, 80, 30, 10, 90, 20, time_segment="MORNING")
    chart = ChartIntelligenceSnapshot(datetime.now(), "NIFTY", final_direction="BEARISH", chart_score=78)
    market = SimpleNamespace(metadata={"data_truth_status": "SAFE"})
    chain = SimpleNamespace(metadata={"premium_risk": "LOW"})
    inputs = clf.from_runtime(regime=regime, chart=chart, market=market, chain=chain, prediction={})
    decision = clf.classify(inputs)
    payload = decision.to_dict()
    assert payload["selected_market_playbook"] == "HIGH_VOL_BEARISH_DIRECTIONAL"
    assert payload["preferred_strategies_from_playbook"][:2] == ["bear_put_spread", "debit_spread_momentum"]
    assert payload["dashboard_playbook_explanation"]
