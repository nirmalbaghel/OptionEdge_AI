from pathlib import Path
from optionedge_ai.intelligence.acceptance import ZoneOIFlowSafetyContractValidator
from tests._zone_oi_acceptance_fixtures import sample_zone_oi_payload


def test_zone_oi_flow_safety_contract_passes_on_payload_and_acceptance_files():
    payload = sample_zone_oi_payload("NIFTY")
    paths = ["optionedge_ai/intelligence/acceptance"]
    result = ZoneOIFlowSafetyContractValidator().validate(payload=payload, paths=paths)
    assert result.status == "PASS"
    assert result.broker_order_safety_status == "PASS"
    assert result.telegram_safety_status == "PASS"
    assert result.historical_fetch_safety_status == "PASS"
    assert result.dashboard_recompute_safety_status == "PASS"


def test_zone_oi_flow_safety_contract_blocks_unsafe_static_reference(tmp_path: Path):
    unsafe = tmp_path / "unsafe.py"
    unsafe.write_text("def x(kite):\n    return kite.place_order()\n")
    result = ZoneOIFlowSafetyContractValidator().validate(paths=[unsafe])
    assert result.status == "FAIL"
    assert result.broker_order_safety_status == "FAIL"
