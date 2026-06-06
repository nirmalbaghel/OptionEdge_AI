from datetime import datetime

from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime, TradingMode
from optionedge_ai.contracts.models import StrategyDecision, RegimeSnapshot, ChartIntelligenceSnapshot, PortfolioRiskSnapshot
from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline


class DummyTruthBuilder:
    def build_strategy_decision_truth(self, *, decision, mode, chain, latency_summary):
        class Truth:
            def to_dict(self_inner):
                return {"latency_sla_status": latency_summary.sla_status, "stage_timings_ms": latency_summary.stage_timings_ms}
        return Truth()


class DummyTruthLogger:
    def log_async(self, payload):
        return "QUEUED"
    def metrics(self):
        return {"queued": 1}


def test_attach_strategy_truth_keeps_non_empty_stage_timings():
    p = DecisionPipeline.__new__(DecisionPipeline)
    p.decision_truth_builder = DummyTruthBuilder()
    p.decision_truth_logger = DummyTruthLogger()
    profiler = DecisionLatencyProfiler("DEC-1", "NIFTY", "PAPER", console_trace_enabled=False)
    profiler.mark("snapshot_fetch", 100.0)
    profiler.mark("data_quality", 10.0)
    decision = StrategyDecision(
        datetime.now(),
        DecisionStatus.NO_TRADE,
        "NIFTY",
        "NO_STRATEGY_CANDIDATE",
        0.0,
        RegimeSnapshot(datetime.now(), MarketRegime.NO_TRADE, 0, 0, 0, 0, 0),
        [], None, None, None,
        ["DATA_UNSAFE"],
        risk_snapshot=PortfolioRiskSnapshot.blocked("DATA_UNSAFE"),
        chart_snapshot=ChartIntelligenceSnapshot(datetime.now(), "NIFTY"),
        decision_intelligence={},
    )
    out = p._attach_strategy_decision_truth(decision, mode=TradingMode.PAPER, chain=None, profiler=profiler)
    summary = out.decision_intelligence["decision_latency_summary"]
    assert summary["stage_timings_ms"]["snapshot_fetch"] == 100.0
    assert summary["stage_timings_ms"]["decision_pipeline_total_ms"] >= 0.0
    assert out.risk_snapshot.approved is False
