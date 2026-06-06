from datetime import datetime
from types import SimpleNamespace

from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime, StrategyFamily
from optionedge_ai.contracts.models import (
    StrategyProfile,
    StrategyCandidate,
    StrategyDecision,
    RegimeSnapshot,
    PortfolioRiskSnapshot,
    ChartIntelligenceSnapshot,
)
from optionedge_ai.decisioning.rejection_classifier import RejectionClassifier
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


def _pipeline():
    p = DecisionPipeline.__new__(DecisionPipeline)
    p.settings = DummySettings({})
    return p


def _candidate(name, score=70.0, family=StrategyFamily.DIRECTIONAL_SPREADS, risk_type="DEFINED_RISK"):
    return StrategyCandidate(
        StrategyProfile(name, family, [MarketRegime.HIGH_VOL], [], risk_type, name),
        score,
        [],
    )


def test_rejection_classifier_does_not_mark_strategy_name_spread_as_spread_failure():
    cls = RejectionClassifier().classify([
        "calendar_spread: Far/next expiry unavailable for calendar/diagonal strategy",
        "backspread: Strategy engine score 42.0 below required 62.0",
    ])
    assert cls.primary != "SPREAD_FAILURE"
    assert "SPREAD_FAILURE" not in [cls.primary, *cls.secondary]
    assert cls.primary in {"FAR_EXPIRY_MISSING", "STRATEGY_SCORE_BELOW_THRESHOLD"}


def test_rejection_classifier_keeps_true_executable_spread_failure():
    cls = RejectionClassifier().classify(["bid-ask spread too wide for selected executable spread legs"])
    assert cls.primary == "SPREAD_FAILURE"


def test_executable_universe_blocks_gamma_and_prioritizes_bearish_small_capital_candidates():
    p = _pipeline()
    regime = RegimeSnapshot(datetime.now(), MarketRegime.HIGH_VOL, 74, 40, 20, 80, 30, time_segment="MORNING")
    chart = ChartIntelligenceSnapshot(datetime.now(), "NIFTY", final_direction="BEARISH", chart_score=75)
    candidates = [_candidate("gamma_scalping", 95, StrategyFamily.VOLATILITY_BUYING, "DYNAMIC_HEDGE"), _candidate("bear_put_spread", 72), _candidate("debit_spread_momentum", 71)]
    out = p._apply_executable_strategy_universe(candidates, regime=regime, chart=chart, mode="PAPER")
    by_name = {c.profile.name: c for c in out}
    assert by_name["gamma_scalping"].eligibility_status == "REJECTED_BEFORE_SCORING"
    assert by_name["gamma_scalping"].primary_reject_reason == "DYNAMIC_HEDGE_RUNTIME_NOT_READY"
    assert by_name["bear_put_spread"].score > 72
    assert by_name["debit_spread_momentum"].score > 71


def test_selected_strategy_never_null_when_rejected_best_candidate_exists():
    p = _pipeline()
    chart = ChartIntelligenceSnapshot(datetime.now(), "NIFTY", final_direction="BEARISH", chart_score=75)
    cand = _candidate("bear_put_spread", 82)
    decision = StrategyDecision(
        datetime.now(),
        DecisionStatus.REJECTED,
        "NIFTY",
        None,
        82,
        RegimeSnapshot(datetime.now(), MarketRegime.HIGH_VOL, 74, 40, 20, 80, 30, time_segment="MORNING"),
        [cand],
        None,
        None,
        None,
        ["NO_APPROVED_EXECUTABLE_STRATEGY"],
        risk_snapshot=PortfolioRiskSnapshot(),
        chart_snapshot=chart,
        decision_intelligence={},
    )
    p._finalize_strategy_selection_audit(decision)
    assert decision.selected_strategy == "bear_put_spread"
    assert decision.selected_strategy_source == "BEST_REJECTED_CANDIDATE"
    assert decision.strategy_approval_status == "REJECTED"
    assert decision.final_trade_status == "NO_TRADE"
    assert decision.risk_snapshot.approved is False
    assert decision.risk_snapshot.status == "NOT_EVALUATED"


def test_selected_strategy_sentinel_when_no_candidate():
    p = _pipeline()
    decision = StrategyDecision(
        datetime.now(),
        DecisionStatus.NO_TRADE,
        "NIFTY",
        None,
        0,
        RegimeSnapshot(datetime.now(), MarketRegime.HIGH_VOL, 74, 40, 20, 80, 30, time_segment="MORNING"),
        [],
        None,
        None,
        None,
        ["NO_APPROVED_EXECUTABLE_STRATEGY"],
        risk_snapshot=PortfolioRiskSnapshot(),
        chart_snapshot=ChartIntelligenceSnapshot(datetime.now(), "NIFTY"),
        decision_intelligence={},
    )
    p._finalize_strategy_selection_audit(decision)
    assert decision.selected_strategy == "NO_STRATEGY_CANDIDATE"
    assert decision.selected_strategy_source == "NO_CANDIDATE"
    assert decision.strategy_approval_status == "NOT_AVAILABLE"
    assert decision.risk_snapshot.approved is False
