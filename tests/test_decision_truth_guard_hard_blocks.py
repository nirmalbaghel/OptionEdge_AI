from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg, RiskRewardResult, StrikeSelectionResult
from optionedge_ai.decisioning.decision_truth_guard import DecisionTruthGuard
from optionedge_ai.options_intelligence.live_option_chain_data_truth import LiveOptionChainDataTruthEngine


class Settings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


@dataclass
class Obj:
    metadata: dict = field(default_factory=dict)
    spot_price: float = 22000.0
    liquidity_score: float = 80.0
    spread_score: float = 80.0
    expiry: str = str(date.today())


@dataclass
class Bundle:
    option_rows: list
    data_quality: object


@dataclass
class DQ:
    approved: bool = True
    source: str = "KITE_UNIFIED_LIVE_OPTION_CHAIN"
    feed_age_seconds: float = 1.0
    fatal: list = field(default_factory=list)
    missing_fields: list = field(default_factory=list)
    stale_symbols: list = field(default_factory=list)


@dataclass
class Profile:
    name: str = "bull_call_spread"
    family: str = "DIRECTIONAL_SPREADS"


@dataclass
class Candidate:
    profile: Profile = field(default_factory=Profile)


def live_row(strike=22000, freshness=1.0):
    return {
        "strike": strike,
        "row_quality": "LIVE_FULL",
        "ce_bid": 10,
        "ce_ask": 11,
        "pe_bid": 9,
        "pe_ask": 10,
        "ce_oi": 1000,
        "pe_oi": 1100,
        "ce_iv": 12,
        "pe_iv": 12,
        "ce_delta": 0.5,
        "pe_delta": -0.5,
        "ce_iv_source": "SOLVED_FROM_LIVE_PRICE",
        "pe_iv_source": "SOLVED_FROM_LIVE_PRICE",
        "ce_quote_freshness": freshness,
        "pe_quote_freshness": freshness,
    }


def test_pre_strategy_guard_blocks_fallback_iv():
    row = live_row()
    row["ce_iv_source"] = "FALLBACK_CONFIG"
    market = Obj(metadata={"option_chain_gate_approved": True, "option_chain_data_status": "LIVE_FULL"})
    bundle = Bundle([row], DQ())
    guard = DecisionTruthGuard(Settings({"quant_scenario.allow_config_fallback_iv": False}))

    result = guard.evaluate_pre_strategy(bundle=bundle, market=market, chain=Obj(), data_ok=True, data_reasons=[])

    assert not result.approved
    assert any("FALLBACK_IV_BLOCK" in r for r in result.reasons)


def test_final_guard_blocks_stale_selected_leg_quote():
    row = live_row(freshness=99.0)
    leg = OptionLeg("NIFTY", str(date.today()), 22000, OptionType.CE, TransactionType.BUY, 50, price=10)
    strike = StrikeSelectionResult("bull_call_spread", str(date.today()), [leg], 90, 90, "ok")
    rr = RiskRewardResult(1000, 500, 2.0, [], 0.55, 100, True, "ok")
    guard = DecisionTruthGuard(Settings({"risk.stale_feed_seconds": 5.0}))

    result = guard.evaluate_final_candidate(bundle=Bundle([row], DQ()), market=Obj(), chain=Obj(), selected=Candidate(), strike=strike, rr=rr, prediction={})

    assert not result.approved
    assert any("SELECTED_LEG_STALE_QUOTE" in r for r in result.reasons)


def test_final_guard_blocks_same_day_high_decay_debit_spread():
    row = live_row(freshness=1.0)
    leg = OptionLeg("NIFTY", str(date.today()), 22000, OptionType.CE, TransactionType.BUY, 50, price=10)
    strike = StrikeSelectionResult("bull_call_spread", str(date.today()), [leg], 90, 90, "ok")
    rr = RiskRewardResult(1000, 500, 2.0, [], 0.55, 100, True, "ok")
    guard = DecisionTruthGuard(Settings({"option_premium_risk.block_same_day_high_decay_debit_spreads": True}))

    result = guard.evaluate_final_candidate(bundle=Bundle([row], DQ()), market=Obj(), chain=Obj(), selected=Candidate(), strike=strike, rr=rr, prediction={"premium_decay_risk": "HIGH", "premium_momentum": "WEAK"})

    assert not result.approved
    assert any("SAME_DAY_DEBIT_SPREAD_PREMIUM_DECAY_BLOCK" in r for r in result.reasons)


def test_option_chain_truth_rejects_config_fallback_iv_when_not_allowed():
    engine = LiveOptionChainDataTruthEngine(Settings({
        "risk.stale_feed_seconds": 5.0,
        "quant_scenario.allow_config_fallback_iv": False,
        "option_chain.min_rows": 1,
        "option_chain.required_depth_each_side": 1,
    }), base_log_path="/tmp/oe_guard_test_logs")
    today = str(date.today())
    raw = [{
        "strike": 22000,
        "ce_ltp": 0,
        "pe_ltp": 0,
        "ce_bid": 0,
        "ce_ask": 0,
        "pe_bid": 0,
        "pe_ask": 0,
        "ce_oi": 1000,
        "pe_oi": 1000,
        "ce_quote_timestamp": datetime.now().isoformat(),
        "pe_quote_timestamp": datetime.now().isoformat(),
    }]

    snapshot = engine.build_from_raw_rows(instrument="NIFTY", expiry=today, spot=22000, rows=raw, persist=False)

    assert not snapshot.gate.approved
    assert "Config fallback IV" in "; ".join(snapshot.gate.fatal)
