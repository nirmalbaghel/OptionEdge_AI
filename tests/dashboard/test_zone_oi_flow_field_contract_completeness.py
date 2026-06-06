from optionedge_ai.intelligence.acceptance import ZoneOIFlowFieldContractValidator
from tests._zone_oi_acceptance_fixtures import sample_zone_oi_payload


def test_patch_1_to_4_field_contract_complete_and_selected_symbol_filtered_nifty():
    payload = sample_zone_oi_payload("NIFTY")
    result = ZoneOIFlowFieldContractValidator().validate(payload, selected_symbol="NIFTY")
    assert result.status == "PASS"
    assert not result.missing_fields
    assert result.selected_symbol_filter_status == "PASS"


def test_patch_1_to_4_field_contract_complete_and_selected_symbol_filtered_banknifty():
    payload = sample_zone_oi_payload("BANKNIFTY")
    result = ZoneOIFlowFieldContractValidator().validate(payload, selected_symbol="BANKNIFTY")
    assert result.status == "PASS"
    assert not result.missing_fields
    assert result.selected_symbol_filter_status == "PASS"


def test_dummy_placeholder_values_are_blocked_but_fake_breakout_term_is_allowed():
    payload = sample_zone_oi_payload("NIFTY")
    payload["summary"][0]["trap_type"] = "FAKE_BREAKOUT"  # legitimate trading term
    assert ZoneOIFlowFieldContractValidator().validate(payload, selected_symbol="NIFTY").status == "PASS"
    payload["summary"][0]["zone_state"] = "DUMMY_VALUE"
    result = ZoneOIFlowFieldContractValidator().validate(payload, selected_symbol="NIFTY")
    assert result.status == "FAIL"
    assert result.dummy_value_paths
