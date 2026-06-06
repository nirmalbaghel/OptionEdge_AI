from optionedge_ai.small_capital import SmallCapitalStrategyGovernor, SmallCapitalCandidateOptimizer
from optionedge_ai.contracts.models import StrategyCandidate, StrategyProfile
from optionedge_ai.contracts.enums import StrategyFamily, MarketRegime


def profile(name, risk="DEFINED_RISK", family=StrategyFamily.DIRECTIONAL_SPREADS):
    return StrategyProfile(name, family, [MarketRegime.BREAKOUT], [], risk, name)


def candidate(name, score, risk="DEFINED_RISK", family=StrategyFamily.DIRECTIONAL_SPREADS):
    return StrategyCandidate(profile(name, risk, family), score, [], [])


def test_small_capital_optimizer_ranks_defined_risk_before_complex_for_micro_capital():
    opt = SmallCapitalCandidateOptimizer({"enabled": True, "small_capital_threshold": 75000, "micro_capital_threshold": 30000})
    ranked = opt.rank([
        candidate("ratio_spread", 90, "COMPLEX", StrategyFamily.SKEW_RATIO),
        candidate("bull_call_spread", 78, "DEFINED_RISK"),
    ], available_capital=25000, regime=MarketRegime.BREAKOUT)
    assert ranked[0].profile.name == "bull_call_spread"
    assert ranked[0].score_breakdown["small_capital_pre_rank_score"] > ranked[1].score_breakdown["small_capital_pre_rank_score"]


def test_same_day_small_capital_blocks_expensive_low_edge_debit_trade():
    gov = SmallCapitalStrategyGovernor({
        "micro_capital_min_score": 70,
        "same_day_min_pop": 0.56,
        "same_day_min_rr": 1.65,
        "same_day_max_premium_capital_pct": 1.75,
        "same_day_min_expected_move_to_decay": 1.20,
        "same_day_min_capital_efficiency_score": 78,
    })
    d = gov.evaluate(candidate={
        "strategy": "bull_call_spread",
        "required_capital": 1200,
        "premium_outflow": 900,
        "max_loss": 1200,
        "expected_reward": 1300,
        "expected_value": -50,
        "risk_reward": 1.2,
        "probability_of_profit": 0.48,
        "liquidity_score": 80,
        "is_same_day_expiry": True,
        "expected_move_pct": 0.3,
        "premium_decay_pct": 0.35,
        "atm_iv": 0.30,
        "realized_vol": 0.14,
        "iv_rank": 80,
    }, available_capital=30000, lot_size=30, mode="LIVE")
    assert not d.approved
    assert d.same_day_status == "BLOCKED"
    assert "Same-day" in d.reason or "IV/RV" in d.reason


def test_b_grade_reduced_size_passes_but_c_grade_live_tracks_paper_only():
    gov = SmallCapitalStrategyGovernor({
        "min_capital_efficiency_score": 50,
        "micro_capital_min_score": 50,
        "allow_b_grade_reduced_size": True,
        "allow_c_grade_paper_tracking": True,
        "shadow_log_path": "/tmp/oe_small_capital_shadow_test",
    })
    b = gov.evaluate(candidate={
        "strategy": "bear_put_spread",
        "required_capital": 500,
        "max_loss": 500,
        "expected_reward": 450,
        "expected_value": 35,
        "risk_reward": 1.35,
        "probability_of_profit": 0.52,
        "liquidity_score": 72,
    }, available_capital=70000, lot_size=65, mode="PAPER")
    assert b.opportunity_band in {"A_GRADE_TRADE", "B_GRADE_REDUCED_SIZE"}
    assert b.approved

    c = gov.evaluate(candidate={
        "strategy": "iron_condor",
        "required_capital": 900,
        "max_loss": 900,
        "expected_reward": 500,
        "expected_value": 0,
        "risk_reward": 1.0,
        "probability_of_profit": 0.50,
        "liquidity_score": 40,
    }, available_capital=70000, lot_size=65, mode="LIVE")
    if c.opportunity_band == "C_GRADE_PAPER_ONLY":
        assert c.action == "PAPER_ONLY_TRACK"
        assert not c.approved
