from optionedge_ai.decision_truth.latency_profiler import slowest_duration_stage, duration_timing_items
from optionedge_ai.validation.runtime_evidence_validator import parse_json_events, validate_runtime_events


def test_slowest_stage_excludes_selected_atm_strike():
    timings = {
        "snapshot_fetch": 3842.8,
        "snapshot_provider.selected_atm_strike": 53800.0,
        "chart_intelligence": 119.0,
        "option_quote_total_ms": 420.0,
    }
    stage, ms = slowest_duration_stage(timings)
    assert stage == "snapshot_fetch"
    assert ms == 3842.8
    assert "snapshot_provider.selected_atm_strike" not in duration_timing_items(timings)


def test_runtime_validator_catches_post_decision_queue_error_and_impossible_timing():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED"}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch","elapsed_ms":3800}
{"status":"SYMBOL_SCAN_EXCEPTION","instrument":"NIFTY","active_stage":"POST_DECISION_SUMMARY_QUEUE","reason":"AttributeError(\"'AppOrchestrator' object has no attribute '_enqueue_no_execution_post_decision'\")"}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"snapshot_fetch":3842.8,"snapshot_provider.selected_atm_strike":23450.0},"timeout_breached":true,"elapsed_seconds":7.4,"sla_status":"BREACHED","slowest_stage":"snapshot_provider.selected_atm_strike","slowest_stage_ms":23450.0}
'''
    report = validate_runtime_events(parse_json_events(text))
    assert report.overall_status == "FAIL"
    details = " ".join(f.detail for f in report.findings)
    assert "post-decision queue" in details or "_enqueue_no_execution_post_decision" in details
    assert "non-duration metric" in details or "slowest_stage is metadata" in details


def test_runtime_validator_catches_repeated_mtf_timeout():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED"}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch","elapsed_ms":3800}
{"status":"SYMBOL_SCAN_STAGE_FAILED","symbol":"NIFTY","stage":"MTF_HISTORICAL_FETCH","timeframe":"1m","result_status":"TIMEOUT"}
{"status":"SYMBOL_SCAN_STAGE_FAILED","symbol":"NIFTY","stage":"MTF_HISTORICAL_FETCH","timeframe":"1m","result_status":"TIMEOUT"}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"snapshot_fetch":3900.0},"timeout_breached":false,"elapsed_seconds":4.2,"sla_status":"SLOW"}
'''
    report = validate_runtime_events(parse_json_events(text))
    details = " ".join(f.detail for f in report.findings)
    assert "repeated MTF timeout" in details or "snapshot_fetch over budget" in details


def test_runtime_validator_enforces_warm_snapshot_cache_target():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED"}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch","elapsed_ms":1700}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"snapshot_fetch":1700.0,"snapshot_provider.raw_option_rows_cache_hit":1.0,"snapshot_provider.expiry_cache_hit":1.0},"timeout_breached":false,"elapsed_seconds":1.9,"sla_status":"OK"}
'''
    report = validate_runtime_events(parse_json_events(text))
    details = " ".join(f.detail for f in report.findings)
    assert "warm snapshot_fetch over target" in details


def test_runtime_validator_allows_warm_snapshot_under_target():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED"}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"snapshot_fetch","elapsed_ms":900}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"snapshot_fetch":900.0,"snapshot_provider.raw_option_rows_cache_hit":1.0,"snapshot_provider.expiry_cache_hit":1.0},"timeout_breached":false,"elapsed_seconds":1.1,"sla_status":"OK"}
'''
    report = validate_runtime_events(parse_json_events(text))
    details = " ".join(f.detail for f in report.findings)
    assert "warm snapshot_fetch over target" not in details
