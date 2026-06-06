from __future__ import annotations

from datetime import datetime

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrikeSelectionResult, StrategyDecision, RiskRewardResult, RegimeSnapshot
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime, TradingMode
from optionedge_ai.decision_truth import DecisionTruthProofBuilder
from optionedge_ai.pricing import ExecutableSpreadPricingEngine


class Settings(dict):
    def get(self, key, default=None):
        return super().get(key, default)


def _engine(**overrides):
    settings = Settings({
        "risk_reward.slippage_pct": 0.0,
        "executable_pricing.slippage_pct": 0.0,
        "executable_pricing.max_bid_ask_spread_pct": 20.0,
        "executable_pricing.min_depth_ratio": 1.0,
        "executable_pricing.min_fill_quality_score": 1.0,
    })
    settings.update(overrides)
    return ExecutableSpreadPricingEngine(settings)


def _chain(rows=None):
    rows = rows or [
        {"strike": 24100, "ce_bid": 90, "ce_ask": 92, "ce_bid_qty": 500, "ce_ask_qty": 450, "ce_ltp": 91, "pe_bid": 82, "pe_ask": 84, "pe_bid_qty": 500, "pe_ask_qty": 500, "pe_ltp": 83},
        {"strike": 24200, "ce_bid": 55, "ce_ask": 60, "ce_bid_qty": 300, "ce_ask_qty": 250, "ce_ltp": 57.5, "pe_bid": 115, "pe_ask": 118, "pe_bid_qty": 400, "pe_ask_qty": 420, "pe_ltp": 116},
        {"strike": 24000, "ce_bid": 145, "ce_ask": 150, "ce_bid_qty": 500, "ce_ask_qty": 500, "ce_ltp": 148, "pe_bid": 50, "pe_ask": 52, "pe_bid_qty": 500, "pe_ask_qty": 500, "pe_ltp": 51},
    ]
    return OptionChainSnapshot(datetime.now(), "NIFTY", "2026-06-25", 24100, rows, atm_strike=24100)


def _leg(strike, opt, tx, qty=50, price=None):
    return OptionLeg("NIFTY", "2026-06-25", strike, opt, tx, qty, price)


def test_bull_call_debit_uses_buy_ask_minus_sell_bid():
    chain = _chain()
    res = _engine().evaluate("bull_call_spread", [_leg(24100, OptionType.CE, TransactionType.BUY), _leg(24200, OptionType.CE, TransactionType.SELL)], chain)
    assert res.executable is True
    assert res.entry_debit == 37.0
    assert res.exit_liquidation_value == 30.0
    assert res.executable_legs[0].price == 92
    assert res.executable_legs[1].price == 55


def test_bear_put_debit_uses_buy_ask_minus_sell_bid():
    chain = _chain()
    res = _engine().evaluate("bear_put_spread", [_leg(24200, OptionType.PE, TransactionType.BUY), _leg(24100, OptionType.PE, TransactionType.SELL)], chain)
    assert res.executable is True
    assert res.entry_debit == 36.0
    assert res.exit_liquidation_value == 31.0


def test_credit_spread_entry_credit_and_close_cost():
    chain = _chain()
    res = _engine().evaluate("bear_call_spread", [_leg(24100, OptionType.CE, TransactionType.SELL), _leg(24200, OptionType.CE, TransactionType.BUY)], chain)
    assert res.spread_type == "CREDIT_SPREAD"
    assert res.entry_credit == 30.0
    assert res.close_cost == 37.0


def test_zero_bid_missing_ask_wide_spread_and_weak_depth_mark_unsafe():
    zero_bid = _chain([{"strike": 24100, "ce_bid": 0, "ce_ask": 92, "ce_bid_qty": 500, "ce_ask_qty": 500, "ce_ltp": 91}])
    assert _engine().evaluate("long_call", [_leg(24100, OptionType.CE, TransactionType.BUY)], zero_bid).executable is False
    missing_ask = _chain([{"strike": 24100, "ce_bid": 90, "ce_ask": None, "ce_bid_qty": 500, "ce_ask_qty": 500, "ce_ltp": 91}])
    assert _engine().evaluate("long_call", [_leg(24100, OptionType.CE, TransactionType.BUY)], missing_ask).executable is False
    wide = _chain([{"strike": 24100, "ce_bid": 10, "ce_ask": 100, "ce_bid_qty": 500, "ce_ask_qty": 500, "ce_ltp": 50}])
    assert _engine(**{"executable_pricing.max_bid_ask_spread_pct": 10.0}).evaluate("long_call", [_leg(24100, OptionType.CE, TransactionType.BUY)], wide).executable is False
    weak = _chain([{"strike": 24100, "ce_bid": 90, "ce_ask": 92, "ce_bid_qty": 10, "ce_ask_qty": 10, "ce_ltp": 91}])
    assert _engine().evaluate("long_call", [_leg(24100, OptionType.CE, TransactionType.BUY, qty=50)], weak).executable is False


def test_slippage_and_charges_are_included():
    chain = _chain()
    res = _engine(**{"executable_pricing.slippage_pct": 1.0}).evaluate("bull_call_spread", [_leg(24100, OptionType.CE, TransactionType.BUY), _leg(24200, OptionType.CE, TransactionType.SELL)], chain)
    assert res.slippage_total > 0
    assert res.charges > 0
    assert res.entry_debit > 37.0


def test_executable_rr_lower_than_midpoint_rr_when_spread_is_wide():
    chain = _chain([
        {"strike": 24100, "ce_bid": 80, "ce_ask": 100, "ce_bid_qty": 500, "ce_ask_qty": 500, "ce_ltp": 90},
        {"strike": 24200, "ce_bid": 40, "ce_ask": 70, "ce_bid_qty": 500, "ce_ask_qty": 500, "ce_ltp": 55},
    ])
    res = _engine(**{"executable_pricing.max_bid_ask_spread_pct": 100.0}).evaluate("bull_call_spread", [_leg(24100, OptionType.CE, TransactionType.BUY), _leg(24200, OptionType.CE, TransactionType.SELL)], chain)
    assert res.midpoint_rr is not None
    assert res.executable_rr is not None
    assert res.executable_rr < res.midpoint_rr


def test_strategy_decision_truth_rr_input_source_becomes_executable_when_valid():
    chain = _chain()
    strike = StrikeSelectionResult("bull_call_spread", chain.expiry, [_leg(24100, OptionType.CE, TransactionType.BUY), _leg(24200, OptionType.CE, TransactionType.SELL)], 80, 80, "")
    priced, pricing = _engine().price_strike_selection(strike, chain)
    rr = RiskRewardResult(pricing.executable_max_profit, pricing.executable_max_loss, pricing.executable_rr or 0, [], 0.5, 1, True, "ok", cost_adjusted_rr=pricing.executable_rr or 0)
    rr.scenario_report["executable_pricing"] = pricing.to_dict()
    regime = RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 80, 80, 10, 30, 20, [])
    decision = StrategyDecision(datetime.now(), DecisionStatus.APPROVED, "NIFTY", "bull_call_spread", 82, regime, [], priced, rr, None, ["approved"], decision_intelligence={"executable_pricing": pricing.to_dict()})
    truth = DecisionTruthProofBuilder().build_strategy_decision_truth(decision=decision, mode=TradingMode.PAPER, chain=chain)
    assert truth.rr_input_source == "EXECUTABLE_BID_ASK"
    assert truth.executable_rr_available is True
    assert truth.executable_rr == pricing.executable_rr
