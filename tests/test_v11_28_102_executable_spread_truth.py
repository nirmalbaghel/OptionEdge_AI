from datetime import date, timedelta

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg
from optionedge_ai.decisioning.rejection_classifier import RejectionClassifier
from optionedge_ai.pricing.executable_spread_pricing_engine import ExecutableSpreadPricingEngine
from optionedge_ai.strategy_construction.strike_combination_optimizer import StrikeCombinationOptimizer


class DummySettings:
    def __init__(self, data=None):
        self.data = data or {}

    def get(self, key, default=None):
        return self.data.get(key, default)


def _settings(extra=None):
    data = {
        "executable_pricing.max_bid_ask_spread_pct": 20.0,
        "executable_pricing.min_depth_ratio": 1.0,
        "executable_pricing.min_fill_quality_score": 20.0,
        "executable_pricing.min_leg_volume": 100.0,
        "executable_pricing.min_leg_oi": 500.0,
        "executable_pricing.min_rr": 1.1,
        "executable_pricing.max_premium_per_trade": 2000.0,
        "executable_pricing.max_premium_capital_pct": 50.0,
        "executable_pricing.block_same_day_expiry": False,
        "risk_reward.reject_below_rr": 1.1,
        "strike_optimizer.min_score": 20.0,
    }
    if extra:
        data.update(extra)
    return DummySettings(data)


def _chain(expiry=None, wide=False, weak=False):
    exp = expiry or str(date.today() + timedelta(days=7))
    def row(strike, pe_bid, pe_ask, ce_bid=8, ce_ask=9):
        qty = 10 if weak else 500
        vol = 10 if weak else 5000
        oi = 50 if weak else 10000
        if wide:
            pe_bid, pe_ask = 1, 20
        return {
            "strike": strike,
            "pe_bid": pe_bid,
            "pe_ask": pe_ask,
            "pe_ltp": (pe_bid + pe_ask) / 2,
            "pe_bid_qty": qty,
            "pe_ask_qty": qty,
            "pe_volume": vol,
            "pe_oi": oi,
            "ce_bid": ce_bid,
            "ce_ask": ce_ask,
            "ce_ltp": (ce_bid + ce_ask) / 2,
            "ce_bid_qty": qty,
            "ce_ask_qty": qty,
            "ce_volume": vol,
            "ce_oi": oi,
        }
    return OptionChainSnapshot(
        timestamp=date.today(),
        instrument="NIFTY",
        expiry=exp,
        spot_price=100.0,
        atm_strike=100.0,
        liquidity_score=80.0,
        spread_score=80.0,
        strikes=[row(50, 4.8, 5.0), row(100, 10.8, 11.0), row(150, 20.8, 21.0)],
    )


def _bear_put_legs(expiry=None, qty=50, lot_size=50):
    exp = expiry or str(date.today() + timedelta(days=7))
    return [
        OptionLeg("NIFTY", exp, 100, OptionType.PE, TransactionType.BUY, qty, lot_size=lot_size),
        OptionLeg("NIFTY", exp, 50, OptionType.PE, TransactionType.SELL, qty, lot_size=lot_size),
    ]


def test_executable_spread_truth_approves_complete_bid_ask_liquid_spread():
    engine = ExecutableSpreadPricingEngine(_settings())
    result = engine.evaluate("bear_put_spread", _bear_put_legs(), _chain(), capital_available=10000)
    assert result.executable is True
    assert result.leg_details and len(result.leg_details) == 2
    assert result.executable_rr is not None and result.executable_rr >= 1.1
    assert result.approval_checks["capital_ok"] is True
    assert not result.reject_reasons


def test_executable_price_missing_and_wide_bid_ask_are_hard_rejection_codes():
    engine = ExecutableSpreadPricingEngine(_settings())
    missing_chain = _chain()
    missing_chain.strikes[0]["pe_bid"] = 0
    missing_result = engine.evaluate("bear_put_spread", _bear_put_legs(), missing_chain, capital_available=10000)
    assert missing_result.executable is False
    assert "EXECUTABLE_PRICE_MISSING" in missing_result.reject_reasons

    wide_result = engine.evaluate("bear_put_spread", _bear_put_legs(), _chain(wide=True), capital_available=10000)
    assert wide_result.executable is False
    assert "BID_ASK_SPREAD_TOO_WIDE" in wide_result.reject_reasons


def test_liquidity_premium_rr_same_day_capital_and_lot_size_rejections_are_explicit():
    weak_result = ExecutableSpreadPricingEngine(_settings()).evaluate("bear_put_spread", _bear_put_legs(), _chain(weak=True), capital_available=10000)
    assert "LOW_OPTION_LIQUIDITY" in weak_result.reject_reasons

    expensive = ExecutableSpreadPricingEngine(_settings({"executable_pricing.max_premium_per_trade": 50.0})).evaluate("bear_put_spread", _bear_put_legs(), _chain(), capital_available=10000)
    assert "PREMIUM_TOO_EXPENSIVE" in expensive.reject_reasons

    low_rr = ExecutableSpreadPricingEngine(_settings({"executable_pricing.min_rr": 99.0})).evaluate("bear_put_spread", _bear_put_legs(), _chain(), capital_available=10000)
    assert "RR_BELOW_THRESHOLD" in low_rr.reject_reasons

    same_day = ExecutableSpreadPricingEngine(_settings({"executable_pricing.block_same_day_expiry": True})).evaluate("bear_put_spread", _bear_put_legs(str(date.today())), _chain(str(date.today())), capital_available=10000)
    assert "SAME_DAY_EXPIRY_BLOCKED" in same_day.reject_reasons

    capital = ExecutableSpreadPricingEngine(_settings()).evaluate("bear_put_spread", _bear_put_legs(), _chain(), capital_available=10)
    assert "CAPITAL_INSUFFICIENT" in capital.reject_reasons

    lot = ExecutableSpreadPricingEngine(_settings()).evaluate("bear_put_spread", _bear_put_legs(qty=75, lot_size=50), _chain(), capital_available=10000)
    assert "LOT_SIZE_INVALID" in lot.reject_reasons


def test_strike_optimizer_reuses_executable_spread_truth_and_reports_leg_level_reasons():
    optimizer = StrikeCombinationOptimizer(_settings(), ExecutableSpreadPricingEngine(_settings()))
    result = optimizer.optimize(strategy_name="bear_put_spread", chain=_chain(weak=True), quantity=50, capital_available=10000)
    assert result.approved is False
    assert result.status == "NO_STRIKE_COMBINATION_SAFE"
    assert result.rejected_candidates
    assert any("LOW_OPTION_LIQUIDITY" in r.get("reject_reasons", []) for r in result.rejected_candidates)


def test_rejection_classifier_maps_new_spread_truth_codes_to_specific_stages():
    classifier = RejectionClassifier()
    assert classifier.classify(["EXECUTABLE_PRICE_MISSING"]).primary == "EXECUTABLE_PRICE_MISSING"
    assert classifier.classify(["BID_ASK_SPREAD_TOO_WIDE"]).primary == "BID_ASK_SPREAD_TOO_WIDE"
    assert classifier.classify(["LOW_OPTION_LIQUIDITY"]).primary == "LOW_OPTION_LIQUIDITY"
    assert classifier.classify(["PREMIUM_TOO_EXPENSIVE"]).primary == "PREMIUM_TOO_EXPENSIVE"
    assert classifier.classify(["CAPITAL_INSUFFICIENT"]).primary == "CAPITAL_INSUFFICIENT"
