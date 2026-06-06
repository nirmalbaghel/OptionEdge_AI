from optionedge_ai.intelligence.acceptance import ZoneOIFlowAcceptanceAuditor
from tests._zone_oi_acceptance_fixtures import sample_zone_oi_payload


def test_acceptance_auditor_marks_patch_1_to_4_contracts_without_claiming_all_gaps_strong():
    payload = sample_zone_oi_payload("NIFTY")
    result = ZoneOIFlowAcceptanceAuditor(project_root=".").audit(payload, selected_symbol="NIFTY")
    assert result.status == "PASS"
    rows = result.coverage_rows
    assert any(r["bucket"] == "Patch 1" and "Supply/Demand" in r["requirement"] for r in rows)
    assert any(r["bucket"] == "Patch 4" and "Volatility" in r["requirement"] for r in rows)
    assert result.limitations
    assert result.paper_live_common_path_status == "PASS"


def test_acceptance_auditor_blocks_when_field_contract_is_broken():
    payload = sample_zone_oi_payload("NIFTY")
    payload["summary"][0].pop("zone_state", None)
    result = ZoneOIFlowAcceptanceAuditor().audit(payload, selected_symbol="NIFTY")
    assert result.status == "FAIL"
    assert any(r["status"] == "BLOCKED_WITH_ROOT_CAUSE" for r in result.coverage_rows)


def test_acceptance_auditor_recursively_blocks_nested_dummy_payload_values():
    payload = sample_zone_oi_payload("NIFTY")
    payload["nested"] = {"deep": {"bad": "PLACEHOLDER"}}
    result = ZoneOIFlowAcceptanceAuditor().audit(payload, selected_symbol="NIFTY")
    assert result.status == "FAIL"
    no_fake_row = next(r for r in result.coverage_rows if r["requirement"] == "No fake/dummy values")
    assert no_fake_row["status"] == "BLOCKED_WITH_ROOT_CAUSE"
    assert "root.nested.deep.bad" in no_fake_row["root_cause_if_partial_or_blocked"]
