from datetime import datetime, timedelta

from optionedge_ai.contracts.models import StrategyDecision, RegimeSnapshot, ChartIntelligenceSnapshot, PortfolioRiskSnapshot
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator


class DummySettings:
    def __init__(self):
        self.values = {"runtime.max_symbol_scan_seconds": 8, "runtime.warn_symbol_scan_seconds": 2}
    def get(self, key, default=None):
        return self.values.get(key, default)


def _decision():
    return StrategyDecision(
        datetime.now(), DecisionStatus.NO_TRADE, "NIFTY", None, 0.0,
        RegimeSnapshot(datetime.now(), MarketRegime.NO_TRADE, 0, 0, 0, 0, 0),
        [], None, None, None, ["NO_TRADE"],
        risk_snapshot=PortfolioRiskSnapshot.blocked("NO_TRADE"),
        chart_snapshot=ChartIntelligenceSnapshot(datetime.now(), "NIFTY"),
        decision_intelligence={
            "snapshot_stage_timings_ms": {"live_snapshot_total_ms": 420.0},
            "decision_latency_summary": {"stage_timings_ms": {"decision_pipeline_total_ms": 1220.0, "playbook_classifier": 12.0}},
        },
    )


def test_timeout_decision_risk_blocks_and_keeps_stage_timings():
    app = AppOrchestrator.__new__(AppOrchestrator)
    diag = {
        "last_completed_stage": "REGIME_CLASSIFIER",
        "completed_stages": ["REGIME_CLASSIFIER"],
        "stage_timings_ms": {"REGIME_CLASSIFIER": 35.0, "CHART_ENGINE_in_progress_ms": 8050.0},
        "slowest_stage": "CHART_ENGINE_in_progress_ms",
        "slowest_stage_ms": 8050.0,
    }
    decision = app._timeout_decision("NIFTY", 8.0, "CHART_ENGINE", diag)
    assert decision.risk_snapshot.approved is False
    assert decision.decision_intelligence["risk_action_after_timeout"] == "BLOCK"
    assert decision.decision_intelligence["decision_latency_summary"]["stage_timings_ms"]
    assert decision.decision_intelligence["decision_latency_summary"]["slowest_stage"] == "CHART_ENGINE_in_progress_ms"
