from datetime import datetime

from optionedge_ai.chart_intelligence.entry_exit_integration import ChartEntryExitIntegrator
from optionedge_ai.contracts.models import ChartIntelligenceSnapshot, EntrySignal, ExitPlan


def test_chart_entry_exit_integrator_rejects_directional_conflict():
    chart = ChartIntelligenceSnapshot(
        datetime.now(),
        "BANKNIFTY",
        final_direction="BEARISH",
        chart_score=76,
        confidence=76,
        mtf_alignment_score=72,
        approved=True,
        invalidation_level=44100,
        target_level=43800,
    )
    entry = EntrySignal(True, "DIRECTIONAL_SPREAD_CONFIRMATION", 44000, 43850, 44300, None, "base")
    enriched = ChartEntryExitIntegrator().enrich_entry_signal(entry, chart, "bull_call_spread", 44000)
    assert not enriched.approved
    assert "CHART_ENTRY_GATE_FAILED" in enriched.invalidation
    assert enriched.stop_loss == 44100


def test_chart_entry_exit_integrator_adds_exit_rules():
    chart = ChartIntelligenceSnapshot(
        datetime.now(),
        "NIFTY",
        final_direction="BULLISH",
        chart_score=70,
        confidence=70,
        mtf_alignment_score=68,
        approved=True,
        invalidation_level=22500,
        target_level=22750,
    )
    plan = ChartEntryExitIntegrator().enrich_exit_plan(ExitPlan(), chart, "bull_call_spread")
    assert any(r.get("type") == "CHART_INVALIDATION_LEVEL" for r in plan.stop_rules)
    assert any(r.get("type") == "CHART_TARGET_LEVEL" for r in plan.target_rules)
