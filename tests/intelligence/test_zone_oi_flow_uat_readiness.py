from optionedge_ai.intelligence.acceptance import ZoneOIFlowUATReadinessEngine
from tests._zone_oi_acceptance_fixtures import sample_zone_oi_payload


def test_uat_readiness_ready_when_required_published_rows_exist():
    payload = sample_zone_oi_payload("NIFTY")
    result = ZoneOIFlowUATReadinessEngine().evaluate(payload, selected_symbol="NIFTY", runtime_ms=10)
    assert result.uat_ready_status == "READY"
    assert result.broker_order_safety_status == "PASS"
    assert result.telegram_safety_status == "PASS"
    assert result.historical_fetch_safety_status == "PASS"
    assert result.paper_live_common_path_status == "PASS"


def test_uat_readiness_blocks_when_core_rows_missing():
    payload = sample_zone_oi_payload("NIFTY", missing_core=True)
    result = ZoneOIFlowUATReadinessEngine().evaluate(payload, selected_symbol="NIFTY")
    assert result.uat_ready_status == "BLOCKED"
    assert "candles" in result.missing_data_inputs
    assert "option_rows" in result.missing_data_inputs


def test_optional_max_pain_vix_missing_is_warning_not_fake_blocker():
    payload = sample_zone_oi_payload("NIFTY")
    payload["summary"][0]["max_pain_status"] = "UNPUBLISHED"
    payload["summary"][0]["india_vix_status"] = "INSUFFICIENT_DATA"
    result = ZoneOIFlowUATReadinessEngine().evaluate(payload, selected_symbol="NIFTY")
    assert result.uat_ready_status == "READY"
    assert any("max_pain_status" in w for w in result.optional_context_warnings)
    assert any("india_vix_status" in w for w in result.optional_context_warnings)


def test_uat_readiness_blocks_when_oi_rows_missing_even_if_data_truth_flag_is_silent():
    payload = sample_zone_oi_payload("NIFTY")
    payload["oi_flow_rows"] = []
    # Simulate a stale/partial data-truth publisher that did not explicitly flag missing option rows.
    payload["data_truth_status"] = [{"source": "unit_test", "status": "OK", "missing_candles": False, "missing_option_rows": False}]
    result = ZoneOIFlowUATReadinessEngine().evaluate(payload, selected_symbol="NIFTY")
    assert result.uat_ready_status == "BLOCKED"
    assert "option_rows" in result.missing_data_inputs
