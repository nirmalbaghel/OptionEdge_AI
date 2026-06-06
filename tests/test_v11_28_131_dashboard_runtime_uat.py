from optionedge_ai.validation.runtime_evidence_validator import parse_json_events, validate_runtime_events


def test_runtime_evidence_validator_accepts_healthy_stage_trace():
    text = '''banner
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED","stage":"index_quote_ms","returned":1}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"CHART_ENGINE"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"CHART_ENGINE","elapsed_ms":25}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"decision_pipeline_total_ms":1200},"timeout_breached":false}
'''
    events = parse_json_events(text)
    report = validate_runtime_events(events)
    assert report.overall_status == "PASS"


def test_runtime_evidence_validator_flags_broad_timeout_and_empty_timings():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED"}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED"}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED"}
{"status":"SYMBOL_SCAN_TIMEOUT_BREACHED","instrument":"NIFTY","active_stage":"DECISION_PIPELINE_RUN_ONCE","stage_timings_ms":{},"risk_action_after_timeout":"BLOCK"}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","timeout_breached":true,"active_stage_on_timeout":"DECISION_PIPELINE_RUN_ONCE","stage_timings_ms":{}}
'''
    report = validate_runtime_events(parse_json_events(text))
    assert report.overall_status == "FAIL"
    details = " ".join(f.detail for f in report.findings)
    assert "broad" in details or "empty" in details
