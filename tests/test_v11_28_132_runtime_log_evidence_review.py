from optionedge_ai.validation.runtime_evidence_validator import parse_json_events, validate_runtime_events


def test_v132_validator_reads_nested_cycle_result_risk_semantics():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED","stage":"index_quote_ms","returned":1}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"CHART_ENGINE"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"CHART_ENGINE","elapsed_ms":20}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"CHART_ENGINE":20,"decision_pipeline_total_ms":1200},"timeout_breached":false,"elapsed_seconds":3.1,"sla_status":"OK"}
{"cycle":1,"result":[{"status":"NO_TRADE","instrument":"NIFTY","selected_strategy":null,"primary_reject_reason":"SCAN_TIMEOUT: test","rejection_stage":"SCAN_SLA_WATCHDOG","risk":{"approved":true,"status":"APPROVED","action":"ALLOW"}}]}
'''
    report = validate_runtime_events(parse_json_events(text))
    assert report.overall_status == "FAIL"
    details = " ".join(f.detail for f in report.findings)
    assert "approved/allow risk semantics" in details


def test_v132_validator_accepts_explainable_null_strategy_and_stage_rows():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED","stage":"index_quote_ms","returned":1}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"NIFTY","cycle":1,"stage":"PLAYBOOK_CLASSIFIER"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"NIFTY","cycle":1,"stage":"PLAYBOOK_CLASSIFIER","elapsed_ms":12}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":1,"stage_timings_ms":{"PLAYBOOK_CLASSIFIER":12,"decision_pipeline_total_ms":900},"timeout_breached":false,"elapsed_seconds":2.1,"sla_status":"OK"}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":2,"stage_timings_ms":{"PLAYBOOK_CLASSIFIER":13,"decision_pipeline_total_ms":910},"timeout_breached":false,"elapsed_seconds":2.0,"sla_status":"OK"}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"NIFTY","cycle":3,"stage_timings_ms":{"PLAYBOOK_CLASSIFIER":11,"decision_pipeline_total_ms":880},"timeout_breached":false,"elapsed_seconds":1.9,"sla_status":"OK"}
{"cycle":1,"result":[{"status":"NO_TRADE","instrument":"NIFTY","selected_strategy":null,"primary_reject_reason":"NO_TRADE_UNSAFE_MARKET","risk":{"approved":false,"status":"BLOCKED","action":"BLOCK"}}]}
'''
    report = validate_runtime_events(parse_json_events(text))
    assert report.overall_status == "PASS"
    assert report.stage_timing_rows
    assert report.stage_timing_rows[0]["slowest_stage"] == "decision_pipeline_total_ms"


def test_v132_validator_flags_unexplained_null_strategy():
    text = '''
{"status":"DASHBOARD_SERVER_STARTED_BACKGROUND"}
{"status":"CONTINUOUS_STARTED"}
{"status":"CYCLE_STARTED","cycle":1}
{"status":"PARALLEL_SYMBOL_SCAN_STARTED","cycle":1}
{"status":"LIVE_SNAPSHOT_STAGE_COMPLETED"}
{"status":"DECISION_PIPELINE_STAGE_STARTED","symbol":"BANKNIFTY","cycle":1,"stage":"STRATEGY_SELECTOR"}
{"status":"DECISION_PIPELINE_STAGE_COMPLETED","symbol":"BANKNIFTY","cycle":1,"stage":"STRATEGY_SELECTOR","elapsed_ms":30}
{"status":"SYMBOL_SCAN_COMPLETED","instrument":"BANKNIFTY","cycle":1,"stage_timings_ms":{"STRATEGY_SELECTOR":30},"timeout_breached":false}
{"cycle":1,"result":[{"status":"NO_TRADE","instrument":"BANKNIFTY","selected_strategy":null}]}
'''
    report = validate_runtime_events(parse_json_events(text))
    details = " ".join(f.detail for f in report.findings)
    assert "selected_strategy is null without explainable reason" in details
