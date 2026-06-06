from __future__ import annotations

from datetime import datetime
from types import SimpleNamespace

from optionedge_ai.intelligence.tradable_opportunity_engine import TradableOpportunityEngine
from optionedge_ai.intelligence.trend_maturity_late_entry_detector import TrendMaturityAndLateEntryDetector
from optionedge_ai.decision_truth.models import StrategyDecisionTruth


def _settings():
    data = {
        "late_entry.max_vwap_distance_pct": 0.75,
        "late_entry.max_ema9_distance_pct": 0.55,
        "late_entry.max_impulse_legs_without_pullback": 4,
        "late_entry.min_retest_score": 45.0,
        "late_entry.min_remaining_move_points": 25.0,
        "tradable_opportunity.min_trade_worthy_score": 68.0,
        "risk_reward.reject_below_rr": 1.0,
    }
    return SimpleNamespace(get=lambda k, d=None: data.get(k, d))


def _candle(i: int, open_: float, close: float, high: float | None = None, low: float | None = None, volume: int = 1000):
    return {
        "time": f"09:{15+i:02d}",
        "open": open_,
        "close": close,
        "high": high if high is not None else max(open_, close) + 2,
        "low": low if low is not None else min(open_, close) - 2,
        "volume": volume,
        "vwap": 100.0,
        "ema9": 101.0,
        "ema21": 100.5,
    }


def _fresh_rows():
    return [_candle(i, 100 + i * 2, 101 + i * 2, volume=1000 + i * 10) for i in range(3)]


def _extended_rows():
    rows = [_candle(i, 100 + i * 2, 102 + i * 2, volume=1000) for i in range(8)]
    rows[-1] = _candle(8, 116, 132, high=138, low=115, volume=4500)
    return rows


def test_fresh_breakout_allowed():
    detector = TrendMaturityAndLateEntryDetector(_settings())
    res = detector.evaluate(
        instrument="NIFTY",
        strategy_name="bull_call_spread",
        market=SimpleNamespace(spot_price=105.0),
        chart=SimpleNamespace(final_direction="BULLISH", chart_score=82.0, target_level=160.0, metadata={"retest_score": 70}),
        mtf_candles={"1m": _fresh_rows()},
        prediction={"premium_decay_risk": "LOW"},
    )
    assert res.approved is True
    assert res.status in {"FRESH_TREND", "CONTINUATION_OK"}


def test_continuation_after_pullback_retest_allowed():
    rows = [_candle(i, 100 + i, 101 + i) for i in range(6)]
    rows[-1]["low"] = rows[-1]["ema9"] - 0.5
    detector = TrendMaturityAndLateEntryDetector(_settings())
    res = detector.evaluate(
        instrument="NIFTY",
        strategy_name="bull_call_spread",
        market=SimpleNamespace(spot_price=106.0),
        chart=SimpleNamespace(final_direction="BULLISH", chart_score=78.0, target_level=155.0, metadata={}),
        mtf_candles={"1m": rows},
        prediction={"premium_decay_risk": "LOW"},
    )
    assert res.approved is True
    assert res.status == "CONTINUATION_OK"


def test_extended_trend_chase_rejected():
    detector = TrendMaturityAndLateEntryDetector(_settings())
    res = detector.evaluate(
        instrument="NIFTY",
        strategy_name="bull_call_spread",
        market=SimpleNamespace(spot_price=132.0),
        chart=SimpleNamespace(final_direction="BULLISH", chart_score=76.0, target_level=140.0, metadata={"retest_score": 20}),
        mtf_candles={"1m": _extended_rows()},
        prediction={"premium_decay_risk": "LOW"},
    )
    assert res.approved is False
    assert res.status in {"LATE_CHASE", "WAIT_FOR_RETEST", "EXHAUSTION_RISK"}
    assert any("LATE" in r or "VWAP" in r or "EXPECTED_REMAINING" in r for r in res.reasons)


def test_premium_inflated_chase_rejected():
    detector = TrendMaturityAndLateEntryDetector(_settings())
    res = detector.evaluate(
        instrument="NIFTY",
        strategy_name="bull_call_spread",
        market=SimpleNamespace(spot_price=110.0),
        chart=SimpleNamespace(final_direction="BULLISH", chart_score=80.0, target_level=165.0, metadata={"retest_score": 70}),
        mtf_candles={"1m": _fresh_rows()},
        prediction={"premium_expansion_pct": 55.0, "premium_decay_risk": "HIGH"},
    )
    assert res.approved is False
    assert res.status == "PREMIUM_EXPANSION_RISK"


def test_market_bullish_but_not_tradable_output():
    engine = TradableOpportunityEngine(_settings())
    maturity = SimpleNamespace(approved=False, status="LATE_CHASE", score=45.0, reasons=["LATE_CHASE"], warnings=[], next_action="Wait for pullback.")
    res = engine.evaluate(
        instrument="NIFTY",
        strategy_name="bull_call_spread",
        market_view="BULLISH",
        chart=SimpleNamespace(chart_score=82.0),
        prediction={"premium_decay_risk": "LOW"},
        rr=SimpleNamespace(approved=True, rr_ratio=2.0),
        executable_pricing={"executable": True, "executable_rr": 1.8, "fill_quality_score": 85},
        trend_maturity=maturity,
    )
    assert res.approved is False
    assert res.status == "WAIT_FOR_PULLBACK"


def test_market_bearish_but_not_tradable_output():
    engine = TradableOpportunityEngine(_settings())
    res = engine.evaluate(
        instrument="NIFTY",
        strategy_name="bear_put_spread",
        market_view="BEARISH",
        chart=SimpleNamespace(chart_score=72.0),
        prediction={"premium_expansion_pct": 60.0},
        rr=SimpleNamespace(approved=True, rr_ratio=2.0),
        executable_pricing={"executable": True, "executable_rr": 1.8, "fill_quality_score": 85},
    )
    assert res.approved is False
    assert res.status == "NO_TRADE_PREMIUM_TRAP"


def test_wait_for_breakout_retest_output():
    engine = TradableOpportunityEngine(_settings())
    maturity = SimpleNamespace(approved=False, status="WAIT_FOR_RETEST", score=58.0, reasons=["BREAKOUT_RETEST_NOT_CONFIRMED"], warnings=[], next_action="Wait for breakout retest.")
    res = engine.evaluate(
        instrument="NIFTY", strategy_name="bull_call_spread", market_view="BULLISH", chart=SimpleNamespace(chart_score=82.0),
        prediction={"premium_decay_risk": "LOW"}, rr=SimpleNamespace(approved=True, rr_ratio=2.0), executable_pricing={"executable": True, "executable_rr": 1.8, "fill_quality_score": 85}, trend_maturity=maturity,
    )
    assert res.status == "WAIT_FOR_BREAKOUT_RETEST"
    assert res.action == "WAIT"


def test_execution_unsafe_keeps_no_trade_execution_unsafe():
    engine = TradableOpportunityEngine(_settings())
    res = engine.evaluate(
        instrument="NIFTY", strategy_name="bull_call_spread", market_view="BULLISH", chart=SimpleNamespace(chart_score=82.0),
        prediction={"premium_decay_risk": "LOW"}, rr=SimpleNamespace(approved=True, rr_ratio=2.0), executable_pricing={"executable": False, "reject_reasons": ["ZERO_BID"]},
    )
    assert res.status == "NO_TRADE_EXECUTION_UNSAFE"
    assert "ZERO_BID" in res.reasons


def test_strategy_decision_truth_contains_tradability_and_late_entry_fields():
    truth = StrategyDecisionTruth(
        symbol="NIFTY",
        market_view="BULLISH",
        tradable_opportunity_status="TRADE_WORTHY",
        tradability_score=78.5,
        direction_score=82.0,
        late_entry_status="FRESH_TREND",
        trend_maturity_status="FRESH_TREND",
        next_action="Proceed",
        late_entry_reject_reasons=[],
        pullback_retest_wait_reason="",
    )
    d = truth.to_dict()
    assert d["tradability_score"] == 78.5
    assert d["direction_score"] == 82.0
    assert d["trend_maturity_status"] == "FRESH_TREND"
