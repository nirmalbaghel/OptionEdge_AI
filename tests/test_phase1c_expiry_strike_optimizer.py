from __future__ import annotations

from datetime import datetime, timedelta

from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime, OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrategyDecision, RegimeSnapshot, ChartIntelligenceSnapshot
from optionedge_ai.decision_truth.proof_builder import DecisionTruthProofBuilder
from optionedge_ai.strategy_construction import ExpirySelectionEngine, StrikeCombinationOptimizer


class Settings:
    def __init__(self, values=None):
        self.values = values or {}
    def get(self, key, default=None):
        return self.values.get(key, default)


def expiry(days: int) -> str:
    return (datetime.now() + timedelta(days=days)).date().isoformat()


def row(strike, ce_bid=20, ce_ask=21, pe_bid=20, pe_ask=21, ce_ltp=None, pe_ltp=None, ce_qty=1000, pe_qty=1000, ce_delta=0.5, pe_delta=-0.5):
    return {
        "strike": strike,
        "ce_bid": ce_bid,
        "ce_ask": ce_ask,
        "ce_bid_qty": ce_qty,
        "ce_ask_qty": ce_qty,
        "ce_ltp": ce_ltp if ce_ltp is not None else (ce_bid + ce_ask) / 2,
        "ce_delta": ce_delta,
        "ce_oi": 100000,
        "ce_volume": 10000,
        "pe_bid": pe_bid,
        "pe_ask": pe_ask,
        "pe_bid_qty": pe_qty,
        "pe_ask_qty": pe_qty,
        "pe_ltp": pe_ltp if pe_ltp is not None else (pe_bid + pe_ask) / 2,
        "pe_delta": pe_delta,
        "pe_oi": 100000,
        "pe_volume": 10000,
    }


def chain(exp, rows=None, meta=None, liquidity=80, spread=85, oi=85):
    return OptionChainSnapshot(
        timestamp=datetime.now(),
        instrument="NIFTY",
        expiry=exp,
        spot_price=20000,
        atm_strike=20000,
        strikes=rows or [
            row(19800, ce_bid=260, ce_ask=262, pe_bid=10, pe_ask=11, ce_delta=0.70, pe_delta=-0.15),
            row(19900, ce_bid=170, ce_ask=172, pe_bid=30, pe_ask=31, ce_delta=0.58, pe_delta=-0.25),
            row(20000, ce_bid=100, ce_ask=101, pe_bid=100, pe_ask=101, ce_delta=0.50, pe_delta=-0.50),
            row(20100, ce_bid=48, ce_ask=49, pe_bid=160, pe_ask=162, ce_delta=0.35, pe_delta=-0.60),
            row(20200, ce_bid=10, ce_ask=11, pe_bid=260, pe_ask=262, ce_delta=0.20, pe_delta=-0.70),
            row(20300, ce_bid=3, ce_ask=4, pe_bid=360, pe_ask=362, ce_delta=0.12, pe_delta=-0.80),
        ],
        liquidity_score=liquidity,
        spread_score=spread,
        oi_score=oi,
        metadata=meta or {},
    )


def test_same_day_high_theta_rejected_when_expected_move_weak():
    c = chain(expiry(0), meta={"premium_decay_risk": "HIGH"})
    result = ExpirySelectionEngine(Settings()).select(c, strategy_name="bull_call_spread", expected_move_points=5, prediction={"premium_decay_risk": "HIGH", "premium_momentum": "WEAK"})
    assert result.status == "NO_EXPIRY_SAFE"
    assert any("THETA_DECAY_TOO_HIGH" in r["reject_reasons"] for r in result.rejected_expiries)


def test_next_weekly_selected_when_nearest_theta_risk_dominates():
    near = expiry(0)
    nxt = expiry(7)
    c = chain(near, meta={"premium_decay_risk": "HIGH", "available_expiries": [near, nxt]})
    result = ExpirySelectionEngine(Settings()).select(c, strategy_name="bull_call_spread", expected_move_points=120, prediction={"premium_decay_risk": "HIGH", "premium_momentum": "WEAK"})
    assert result.approved
    assert result.selected_expiry == nxt
    assert result.expiry_source.startswith("EXPIRY_SELECTION_ENGINE")


def test_no_expiry_safe_returns_no_expiry_safe_when_all_fail_liquidity():
    c = chain(expiry(7), liquidity=10, spread=10, oi=10)
    result = ExpirySelectionEngine(Settings()).select(c, strategy_name="bull_call_spread", expected_move_points=80)
    assert result.status == "NO_EXPIRY_SAFE"
    assert result.selected_expiry is None


def test_multiple_spread_widths_generated_and_ranked():
    optimizer = StrikeCombinationOptimizer(Settings({"strike_optimizer.min_executable_rr": 0.1, "strike_optimizer.min_score": 20}))
    result = optimizer.optimize(strategy_name="bull_call_spread", chain=chain(expiry(7)), quantity=50, expected_move_points=250)
    labels = {c.structure_label for c in result.candidates}
    assert len(result.candidates) >= 3
    assert any("20000_20100" in label for label in labels)
    assert result.candidates[0].score >= result.candidates[-1].score


def test_atm_one_step_not_auto_selected_when_other_candidate_has_better_executable_rr():
    rows = [
        row(19900, ce_bid=190, ce_ask=191, ce_delta=0.58),
        row(20000, ce_bid=100, ce_ask=130, ce_delta=0.50),  # wide/poor ATM buy
        row(20100, ce_bid=70, ce_ask=71, ce_delta=0.35),
        row(20200, ce_bid=40, ce_ask=41, ce_delta=0.25),
        row(20300, ce_bid=5, ce_ask=6, ce_delta=0.15),
    ]
    c = chain(expiry(7), rows=rows)
    optimizer = StrikeCombinationOptimizer(Settings({"strike_optimizer.min_executable_rr": 0.1, "strike_optimizer.min_score": 20}))
    result = optimizer.optimize(strategy_name="bull_call_spread", chain=c, quantity=50, expected_move_points=300)
    assert result.selected is not None
    assert result.selected.structure_label != "CE_DEBIT_20000_20100"


def test_zero_bid_missing_ask_wide_spread_and_weak_depth_rejections_recorded():
    rows = [
        row(20000, ce_bid=100, ce_ask=101, ce_qty=1),
        row(20100, ce_bid=0, ce_ask=15, ce_qty=1),
        row(20200, ce_bid=5, ce_ask=0, ce_qty=1),
        row(20300, ce_bid=5, ce_ask=25, ce_qty=1),
    ]
    c = chain(expiry(7), rows=rows)
    optimizer = StrikeCombinationOptimizer(Settings({"strike_optimizer.min_executable_rr": 0.1, "strike_optimizer.min_score": 20}))
    result = optimizer.optimize(strategy_name="bull_call_spread", chain=c, quantity=50, expected_move_points=300)
    flat = {reason for r in result.rejected_candidates for reason in r.get("reject_reasons", [])}
    assert "ZERO_BID" in flat or "DATA_UNSAFE" in flat
    assert "MISSING_ASK" in flat or "DATA_UNSAFE" in flat
    assert "WIDE_BID_ASK" in flat or "WEAK_DEPTH" in flat


def test_best_executable_rr_candidate_selected_and_reject_reasons_recorded():
    optimizer = StrikeCombinationOptimizer(Settings({"strike_optimizer.min_executable_rr": 0.1, "strike_optimizer.min_score": 20}))
    result = optimizer.optimize(strategy_name="bear_put_spread", chain=chain(expiry(7)), quantity=50, expected_move_points=250)
    assert result.approved
    assert result.selected is not None
    assert result.selected.executable_pricing.executable_rr is not None
    assert isinstance(result.rejected_candidates, list)


def test_strategy_decision_truth_contains_expiry_and_strike_candidate_ranking():
    c = chain(expiry(7))
    expiry_result = ExpirySelectionEngine(Settings()).select(c, strategy_name="bull_call_spread", expected_move_points=150)
    optimizer = StrikeCombinationOptimizer(Settings({"strike_optimizer.min_executable_rr": 0.1, "strike_optimizer.min_score": 20}))
    opt = optimizer.optimize(strategy_name="bull_call_spread", chain=c, quantity=50, expected_move_points=150)
    strike = optimizer.to_strike_selection_result(opt, liquidity_score=c.liquidity_score, spread_score=c.spread_score)
    c.metadata["expiry_selection"] = expiry_result.to_dict()
    c.metadata["strike_optimization"] = opt.to_dict()
    decision = StrategyDecision(
        timestamp=datetime.now(),
        status=DecisionStatus.APPROVED,
        instrument="NIFTY",
        selected_strategy="bull_call_spread",
        final_score=80,
        regime=RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 0.8, 80, 10, 20, 10),
        candidates=[],
        strike_selection=strike,
        risk_reward=None,
        execution_plan=None,
        reasons=[],
        chart_snapshot=ChartIntelligenceSnapshot(datetime.now(), "NIFTY", final_direction="BULLISH"),
        decision_intelligence={"expiry_selection": expiry_result.to_dict(), "strike_optimization": opt.to_dict()},
    )
    truth = DecisionTruthProofBuilder().build_strategy_decision_truth(decision=decision, mode="PAPER", chain=c)
    assert truth.expiry_candidate_table
    assert truth.selected_expiry_score is not None
    assert truth.strike_candidate_ranking
    assert truth.selected_candidate_reason
