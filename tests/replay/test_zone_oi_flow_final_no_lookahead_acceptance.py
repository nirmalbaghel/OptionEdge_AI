from optionedge_ai.intelligence.acceptance import ZoneOIFlowNoLookaheadValidator
from tests._zone_oi_acceptance_fixtures import sample_zone_oi_payload


def test_final_replay_no_lookahead_acceptance_passes():
    payload = sample_zone_oi_payload("NIFTY")
    result = ZoneOIFlowNoLookaheadValidator().validate(payload["replay_rows"])
    assert result.status == "PASS"
    assert result.checked_rows > 0


def test_final_replay_no_lookahead_acceptance_detects_future_source_time():
    payload = sample_zone_oi_payload("NIFTY")
    payload["replay_rows"][0]["no_lookahead_source_time"] = "2099-01-01 09:15:00"
    result = ZoneOIFlowNoLookaheadValidator().validate(payload["replay_rows"])
    assert result.status == "FAIL"
    assert result.violations
