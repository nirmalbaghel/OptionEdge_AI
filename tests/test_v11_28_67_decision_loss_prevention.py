from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg, RiskRewardResult, StrikeSelectionResult
from optionedge_ai.decisioning.decision_truth_guard import DecisionTruthGuard
from optionedge_ai.position_management.models import ManagedPosition, PositionLegState
from optionedge_ai.position_management.partial_exit_engine import PartialExitEngine


class Settings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


@dataclass
class Obj:
    metadata: dict = field(default_factory=dict)
    liquidity_score: float = 80.0
    spread_score: float = 80.0


@dataclass
class Bundle:
    option_rows: list
    data_quality: object = None


@dataclass
class Profile:
    name: str = "bull_call_spread"
    family: str = "DIRECTIONAL_SPREADS"


@dataclass
class Candidate:
    profile: Profile = field(default_factory=Profile)


def live_row(**overrides):
    row = {
        "strike": 22000,
        "row_quality": "LIVE_FULL",
        "ce_bid": 10,
        "ce_ask": 10.2,
        "pe_bid": 9,
        "pe_ask": 9.2,
        "ce_bid_qty": 100,
        "ce_ask_qty": 100,
        "pe_bid_qty": 100,
        "pe_ask_qty": 100,
        "ce_volume": 1000,
        "pe_volume": 1000,
        "ce_oi": 1000,
        "pe_oi": 1000,
        "ce_iv_source": "SOLVED_FROM_LIVE_PRICE",
        "pe_iv_source": "SOLVED_FROM_LIVE_PRICE",
        "ce_quote_freshness": 1.0,
        "pe_quote_freshness": 1.0,
    }
    row.update(overrides)
    return row


def selected_strike():
    leg = OptionLeg("NIFTY", str(date.today()), 22000, OptionType.CE, TransactionType.BUY, 50, price=10, tradingsymbol="NIFTYCE", lot_size=50)
    return StrikeSelectionResult("bull_call_spread", str(date.today()), [leg], 90, 90, "ok")


def rr(**overrides):
    base = dict(max_profit=1000, max_loss=500, rr_ratio=2.0, breakevens=[], probability_of_profit=0.55, expected_value=100, approved=True, reason="ok", cost_adjusted_rr=2.0, slippage_adjusted_ev=50.0)
    base.update(overrides)
    return RiskRewardResult(**base)


def test_blocks_selected_leg_wide_bid_ask_and_low_depth():
    guard = DecisionTruthGuard(Settings({
        "option_premium_risk.require_premium_momentum_on_expiry": False,
        "decision_truth_hard_gate.max_selected_leg_bid_ask_spread_pct": 3.0,
        "decision_truth_hard_gate.min_selected_leg_bid_qty": 10,
        "decision_truth_hard_gate.min_selected_leg_ask_qty": 10,
    }))
    row = live_row(ce_bid=10, ce_ask=12, ce_bid_qty=1, ce_ask_qty=1)
    result = guard.evaluate_final_candidate(bundle=Bundle([row]), market=Obj(), chain=Obj(), selected=Candidate(), strike=selected_strike(), rr=rr(slippage_adjusted_ev=10), prediction={"mtf_alignment_score": 90})
    assert not result.approved
    assert any("SELECTED_LEG_WIDE_BID_ASK" in r for r in result.reasons)
    assert any("SELECTED_LEG_BID_DEPTH_LOW" in r for r in result.reasons)


def test_blocks_slippage_adjusted_negative_ev():
    guard = DecisionTruthGuard(Settings({"decision_truth_hard_gate.require_positive_slippage_adjusted_ev": True, "option_premium_risk.require_premium_momentum_on_expiry": False}))
    result = guard.evaluate_final_candidate(bundle=Bundle([live_row()]), market=Obj(), chain=Obj(), selected=Candidate(), strike=selected_strike(), rr=rr(slippage_adjusted_ev=-1), prediction={"mtf_alignment_score": 90})
    assert not result.approved
    assert any("OPTION_PREMIUM_SLIPPAGE_EV_BLOCK" in r for r in result.reasons)


def test_blocks_max_loss_above_configured_trade_risk_budget():
    guard = DecisionTruthGuard(Settings({
        "risk.simulated_capital": 200000,
        "risk.max_trade_risk_pct": 0.25,
        "small_capital_growth_mode.no_trade_if_one_loss_can_damage_capital": True,
        "option_premium_risk.require_premium_momentum_on_expiry": False,
    }))
    result = guard.evaluate_final_candidate(bundle=Bundle([live_row()]), market=Obj(), chain=Obj(), selected=Candidate(), strike=selected_strike(), rr=rr(max_loss=1000, slippage_adjusted_ev=10), prediction={"mtf_alignment_score": 90})
    assert not result.approved
    assert any("MAX_LOSS_RISK_BUDGET_BLOCK" in r for r in result.reasons)


def test_blocks_excess_probability_of_max_loss():
    guard = DecisionTruthGuard(Settings({
        "risk_reward.max_probability_max_loss": 0.28,
        "option_premium_risk.require_premium_momentum_on_expiry": False,
    }))
    result = guard.evaluate_final_candidate(bundle=Bundle([live_row()]), market=Obj(), chain=Obj(), selected=Candidate(), strike=selected_strike(), rr=rr(probability_of_max_loss=0.42, slippage_adjusted_ev=10), prediction={"mtf_alignment_score": 90})
    assert not result.approved
    assert any("MAX_LOSS_PROBABILITY_BLOCK" in r for r in result.reasons)


def test_blocks_event_shock_and_mtf_conflict():
    guard = DecisionTruthGuard(Settings({"decision_truth_hard_gate.min_mtf_alignment_score": 70, "option_premium_risk.require_premium_momentum_on_expiry": False}))
    result = guard.evaluate_final_candidate(
        bundle=Bundle([live_row()]), market=Obj(metadata={"event_lock_active": True}), chain=Obj(), selected=Candidate(), strike=selected_strike(), rr=rr(slippage_adjusted_ev=10),
        prediction={"mtf_conflict": True, "mtf_alignment_score": 40},
    )
    assert not result.approved
    assert any("EVENT_SHOCK_BLOCK" in r for r in result.reasons)
    assert any("MTF_CONFLICT_BLOCK" in r for r in result.reasons)


def managed_position(entry=20.0, current=8.0):
    legs = [PositionLegState("L1", "NIFTY", str(date.today()), 22000, "CE", "BUY", 50, 50, entry, current, tradingsymbol="NIFTYCE", lot_size=50)]
    return ManagedPosition(
        schema_version="x", trade_id="T1", decision_id="D1", snapshot_id="S1", instrument="NIFTY", strategy="bull_call_spread", mode="PAPER", status="OPEN", entry_time="now", legs=legs,
        entry_price=entry, stop_loss=None, target=None, initial_quantity=50, open_quantity=50,
        metadata={"entry_spread_value": entry, "current_spread_value": current},
    )


def test_hard_exit_on_spread_collapse_before_hold():
    engine = PartialExitEngine(Settings({"partial_exit.enabled": True, "exit_protection.enabled": True, "exit_protection.max_spread_collapse_pct": 50.0}))
    decision = engine.evaluate(managed_position(), {"entry_spread_value": 20.0, "current_spread_value": 8.0, "price_status": "LIVE", "pnl_reliability": "OK"})
    assert decision.status == "EXIT_ACTIONS"
    assert decision.actions
    assert decision.actions[0].stage_name == "HARD_PROTECTION_EXIT"
    assert decision.actions[0].exit_quantity == 50
