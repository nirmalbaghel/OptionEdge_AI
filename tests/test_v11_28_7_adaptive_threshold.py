from types import SimpleNamespace

from optionedge_ai.intelligence.adaptive_threshold_engine import AdaptiveThresholdEngine
from optionedge_ai.intelligence.models import IntelligenceCheck


def test_adaptive_threshold_reduces_only_for_protected_strong_trend_continuation():
    engine = AdaptiveThresholdEngine()
    trend = IntelligenceCheck("trend_day_classifier", True, "ALLOW", 86, "INFO", [], [], {"trend_day_type":"STRONG_BULLISH_TREND_DAY"})
    lunch = IntelligenceCheck("lunch_chop_context_analyzer", True, "ALLOW_REDUCED_SIZE", 70, "WARN", [], [], {"lunch_context":"HEALTHY_TREND_PULLBACK"})
    cont = IntelligenceCheck("trend_continuation_permission_engine", True, "ALLOW_REDUCED_SIZE", 83, "WARN", [], [], {})
    market = IntelligenceCheck("market", True, "ALLOW", 75, "INFO", [], [], {})
    premium = IntelligenceCheck("premium", True, "ALLOW", 72, "INFO", [], [], {})
    risk = IntelligenceCheck("risk", True, "ALLOW", 78, "INFO", [], [], {})
    entry = IntelligenceCheck("entry", True, "ALLOW", 69, "INFO", [], [], {})
    order = IntelligenceCheck("order", True, "ALLOW", 70, "INFO", [], [], {})
    chain = SimpleNamespace(liquidity_score=70, spread_score=70)
    out = engine.evaluate(
        quality_score=72.5,
        base_watch_score=75,
        base_execute_score=85,
        final_gate_ready=True,
        trend_day=trend,
        lunch_context=lunch,
        continuation=cont,
        market_check=market,
        premium_check=premium,
        risk_check=risk,
        entry_check=entry,
        order_check=order,
        chain=chain,
        prediction={},
    )
    assert out.approved
    assert out.action == "ALLOW_REDUCED_SIZE"
    assert out.metrics["required_execute_score"] <= 75


def test_adaptive_threshold_blocks_low_liquidity_even_on_trend_day():
    engine = AdaptiveThresholdEngine()
    ok = IntelligenceCheck("x", True, "ALLOW", 90, "INFO", [], [], {"trend_day_type":"STRONG_BULLISH_TREND_DAY", "lunch_context":"HEALTHY_TREND_PULLBACK"})
    cont = IntelligenceCheck("cont", True, "ALLOW_REDUCED_SIZE", 90, "INFO", [], [], {})
    chain = SimpleNamespace(liquidity_score=20, spread_score=70)
    out = engine.evaluate(
        quality_score=90,
        base_watch_score=75,
        base_execute_score=85,
        final_gate_ready=True,
        trend_day=ok,
        lunch_context=ok,
        continuation=cont,
        market_check=ok,
        premium_check=ok,
        risk_check=ok,
        entry_check=ok,
        order_check=ok,
        chain=chain,
        prediction={},
    )
    assert not out.approved
    assert out.metrics["hard_block"] is True
