import time

from optionedge_ai.decision_truth.latency_profiler import HotPathFunctionProfiler


def test_function_profiler_captures_slow_subcall():
    profiler = HotPathFunctionProfiler(symbol="NIFTY", decision_id="D1", cycle=1, slow_call_threshold_ms=1)
    with profiler.call("chart_intelligence", "ChartIntelligenceEngine.analyze", module="optionedge_ai.chart_intelligence", category="cpu"):
        time.sleep(0.002)
    summary = profiler.summary()
    assert summary["call_count"] == 1
    assert summary["top_slow_calls"][0]["function_name"] == "ChartIntelligenceEngine.analyze"
    assert summary["violations"]
