from __future__ import annotations

from optionedge_ai.unified_truth import UnifiedTruthCentralReadMode


def test_central_read_resolves_same_truth_id_and_layers():
    reader = UnifiedTruthCentralReadMode()
    data = {
        "unified_data_truth": [{
            "timestamp": "2026-05-27T10:00:00",
            "truth_id": "UTH-ABC",
            "instrument": "BANKNIFTY",
            "global_status": "APPROVED",
        }],
        "unified_market_data_truth": [{
            "timestamp": "2026-05-27T10:00:01",
            "truth_id": "UTH-ABC",
            "instrument": "BANKNIFTY",
            "layer": "MARKET_DATA_TRUTH",
            "status": "LIVE_FULL",
            "score": 100,
            "action": "ALLOW",
            "reason": "spot fresh",
        }],
        "unified_option_chain_truth": [{
            "timestamp": "2026-05-27T10:00:02",
            "truth_id": "UTH-ABC",
            "instrument": "BANKNIFTY",
            "layer": "OPTION_CHAIN_DATA_TRUTH",
            "status": "LIVE_FULL",
            "score": 100,
            "action": "ALLOW",
            "reason": "chain fresh",
        }],
    }
    rows = reader.build_read_rows(data, instrument="BANKNIFTY")
    snap = rows["unified_central_read_snapshot"][0]
    assert snap["truth_id"] == "UTH-ABC"
    assert snap["read_mode"] == "CENTRAL_READ_MODE"
    assert snap["read_status"] == "CENTRAL_READ_PARTIAL"  # only two critical layers provided in this unit fixture
    layers = rows["unified_central_read_layers"]
    assert any(r.get("layer") == "MARKET_DATA_TRUTH" and r.get("central_read_status") == "READ_FROM_UNIFIED_TRUTH" for r in layers)
    assert any(r.get("layer") == "OPTION_CHAIN_DATA_TRUTH" and r.get("central_read_status") == "READ_FROM_UNIFIED_TRUTH" for r in layers)
    assert all(r.get("truth_id") == "UTH-ABC" for r in layers)


def test_central_read_marks_missing_truth_without_fake_fallback():
    reader = UnifiedTruthCentralReadMode()
    rows = reader.build_read_rows({}, instrument="NIFTY")
    snap = rows["unified_central_read_snapshot"][0]
    assert snap["read_status"] == "NO_CENTRAL_TRUTH"
    assert snap["read_action"] == "WAIT_FOR_UNIFIED_TRUTH"
    assert snap["fake_dummy_data"] is False
    missing = rows["unified_central_read_layers"]
    assert missing
    assert all(r["central_read_status"] == "MISSING_CENTRAL_READ_LAYER" for r in missing)
    assert all(r["no_silent_fallback_policy"] for r in missing)


def test_prefer_central_rows_preserves_legacy_rows_as_visible_only():
    reader = UnifiedTruthCentralReadMode()
    fallback = [{"instrument": "NIFTY", "status": "LEGACY", "value": 1}]
    out = reader.prefer_central_rows({}, "MARKET_DATA_TRUTH", fallback, instrument="NIFTY")
    assert out[0]["central_read_status"] == "LEGACY_FALLBACK_VISIBLE_ONLY"
    assert out[0]["truth_layer"] == "MARKET_DATA_TRUTH"

    data = {"unified_market_data_truth": [{"truth_id": "UTH-1", "instrument": "NIFTY", "layer": "MARKET_DATA_TRUTH", "status": "LIVE_FULL"}], "unified_data_truth": [{"truth_id": "UTH-1", "instrument": "NIFTY"}]}
    central = reader.prefer_central_rows(data, "MARKET_DATA_TRUTH", fallback, instrument="NIFTY")
    assert central[0]["central_read_status"] == "READ_FROM_UNIFIED_TRUTH"
    assert central[0]["truth_id"] == "UTH-1"
