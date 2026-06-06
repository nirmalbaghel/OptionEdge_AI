from optionedge_ai.decision_truth.models import StrategyDecisionTruth
from optionedge_ai.intelligence.advanced_exit_intelligence_engine import AdvancedExitIntelligenceEngine
from optionedge_ai.intelligence.spread_value_exit_truth_engine import SpreadValueExitTruthEngine


class Settings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, key, default=None):
        return self.data.get(key, default)


def _engine():
    return SpreadValueExitTruthEngine(Settings({
        "exit_intelligence.spread_stop_loss_pct": 0.40,
        "exit_intelligence.spread_collapse_exit_pct": 0.80,
        "exit_intelligence.max_leg_quote_age_seconds": 5,
    }))


def _debit_position(long_bid=40, long_ask=41, short_bid=24, short_ask=25, entry=20.0):
    return {
        "strategy": "bull_call_spread",
        "entry_spread_value": entry,
        "protection_status": "VERIFIED",
        "fill_verified": "YES",
        "legs": [
            {"tradingsymbol": "NIFTY_CE_24000", "transaction": "BUY", "entry_price": 50, "bid": long_bid, "ask": long_ask, "quote_age_seconds": 1},
            {"tradingsymbol": "NIFTY_CE_24100", "transaction": "SELL", "entry_price": 30, "bid": short_bid, "ask": short_ask, "quote_age_seconds": 1},
        ],
    }


def _credit_position(short_bid=36, short_ask=38, hedge_bid=20, hedge_ask=21, entry=15.0):
    return {
        "strategy": "bear_call_credit_spread",
        "entry_spread_value": entry,
        "protection_status": "VERIFIED",
        "fill_verified": "YES",
        "legs": [
            {"tradingsymbol": "NIFTY_CE_24100", "transaction": "SELL", "entry_price": 36, "bid": short_bid, "ask": short_ask, "quote_age_seconds": 1},
            {"tradingsymbol": "NIFTY_CE_24200", "transaction": "BUY", "entry_price": 21, "bid": hedge_bid, "ask": hedge_ask, "quote_age_seconds": 1},
        ],
    }


def test_debit_spread_liquidation_equals_long_bid_minus_short_ask():
    out = _engine().evaluate(position=_debit_position(long_bid=40, short_ask=25))
    assert out.spread_value_truth_status == "TRUE_LONG_BID_SHORT_ASK"
    assert out.executable_liquidation_value == 15.0
    assert out.current_spread_value == 15.0


def test_credit_spread_close_cost_equals_short_ask_minus_hedge_bid():
    out = _engine().evaluate(position=_credit_position(short_ask=38, hedge_bid=20))
    assert out.spread_value_truth_status == "TRUE_SHORT_ASK_HEDGE_BID"
    assert out.executable_close_cost == 18.0
    assert out.current_spread_value == 18.0


def test_40_percent_spread_loss_triggers_exit_spread_stop():
    # entry 20, current liquidation 12 => 40% loss
    out = _engine().evaluate(position=_debit_position(long_bid=37, short_ask=25, entry=20))
    assert out.exit_truth_state == "EXIT_SPREAD_STOP"
    assert out.exit_required is True
    assert out.next_exit_action == "EXIT_NOW"


def test_80_percent_collapse_triggers_critical_exit():
    # entry 20, current liquidation 4 => 80% loss
    out = _engine().evaluate(position=_debit_position(long_bid=29, short_ask=25, entry=20))
    assert out.exit_truth_state == "EXIT_CRITICAL_COLLAPSE"
    assert out.exit_required is True
    assert out.urgency == "CRITICAL"


def test_stale_long_leg_quote_blocks_hold():
    p = _debit_position()
    p["legs"][0]["quote_age_seconds"] = 99
    out = _engine().evaluate(position=p)
    assert out.exit_truth_state == "UNSAFE_STALE_LEG_QUOTE"
    assert out.exit_required is True
    assert "STALE_LEG_QUOTE" in out.exit_reason


def test_stale_short_leg_quote_blocks_hold():
    p = _debit_position()
    p["legs"][1]["quote_age_seconds"] = 99
    out = _engine().evaluate(position=p)
    assert out.exit_truth_state == "UNSAFE_STALE_LEG_QUOTE"
    assert out.exit_required is True


def test_missing_protection_marks_unsafe():
    p = _debit_position()
    p["protection_status"] = "MISSING"
    out = _engine().evaluate(position=p)
    assert out.exit_truth_state == "UNSAFE_PROTECTION_MISSING"
    assert out.exit_required is True


def test_fill_unverified_marks_unsafe():
    p = _debit_position()
    p["fill_verified"] = "NO"
    out = _engine().evaluate(position=p)
    assert out.exit_truth_state == "UNSAFE_FILL_UNVERIFIED"
    assert out.exit_required is True


def test_position_mismatch_marks_unsafe():
    p = _debit_position()
    p["position_mismatch"] = True
    out = _engine().evaluate(position=p)
    assert out.exit_truth_state == "UNSAFE_POSITION_MISMATCH"
    assert out.exit_required is True


def test_normal_profitable_spread_returns_hold_safe():
    out = _engine().evaluate(position=_debit_position(long_bid=55, short_ask=25, entry=20))
    assert out.exit_truth_state == "HOLD_SAFE"
    assert out.exit_required is False
    assert out.spread_profit_pct == 50.0


def test_advanced_exit_fallback_is_labelled_when_legacy_spread_fields_used():
    position = {
        "strategy": "bull_call_spread",
        "entry_spread_value": 20.0,
        "current_spread_value": 12.0,
        "protection_status": "VERIFIED",
        "fill_verified": "YES",
    }
    plan = AdvancedExitIntelligenceEngine(Settings({"exit_intelligence.spread_stop_loss_pct": 0.40})).evaluate_position(position=position)
    truth = position["spread_value_exit_truth"]
    assert plan.action in {"EXIT_SPREAD_STOP_LOSS", "EXIT_SPREAD_COLLAPSE"}
    assert truth["spread_value_truth_status"] == "FALLBACK_ENTRY_CURRENT_SPREAD_FIELDS"
    assert truth["fallback_used"] is True
    assert "FALLBACK_ADVANCED_EXIT_INTELLIGENCE_USED" in truth["warnings"]


def test_strategy_decision_truth_has_exit_truth_fields():
    truth = StrategyDecisionTruth(
        spread_value_truth_status="TRUE_LONG_BID_SHORT_ASK",
        executable_liquidation_value=15.0,
        executable_close_cost=None,
        spread_loss_pct=40.0,
        spread_profit_pct=0.0,
        exit_truth_state="EXIT_SPREAD_STOP",
        exit_required=True,
        exit_reason="Spread stop hit",
        unsafe_position_reason="",
        protection_status="VERIFIED",
        fill_verification_status="YES",
        next_exit_action="EXIT_NOW",
    )
    d = truth.to_dict()
    assert d["exit_truth_state"] == "EXIT_SPREAD_STOP"
    assert d["exit_required"] is True
    assert d["executable_liquidation_value"] == 15.0
