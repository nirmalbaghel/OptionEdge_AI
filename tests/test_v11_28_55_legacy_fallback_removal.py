from optionedge_ai.unified_truth import UnifiedTruthCentralReadMode, UnifiedTruthLegacyFallbackPolicy


def test_legacy_fallback_policy_disables_rows_visible_only():
    policy = UnifiedTruthLegacyFallbackPolicy()
    rows = policy.annotate_visible_only(
        [{"timestamp": "2026-05-27T09:15:00", "instrument": "NIFTY", "source": "decision_summary_fallback"}],
        layer="DECISION_EXPLANATION_TRUTH",
        source_category="decision_fusion",
        truth_id="UTH-TEST",
    )
    assert rows[0]["legacy_fallback_status"] == "DISABLED_VISIBLE_ONLY"
    assert rows[0]["execution_eligible"] is False
    assert rows[0]["report_truth_eligible"] is False
    assert rows[0]["dashboard_truth_eligible"] is False
    assert rows[0]["fake_dummy_data"] is False


def test_central_read_prefer_central_rows_does_not_silently_use_fallback():
    reader = UnifiedTruthCentralReadMode()
    rows = reader.prefer_central_rows(
        {},
        "OPTION_CHAIN_DATA_TRUTH",
        [{"instrument": "BANKNIFTY", "source": "trade_legs_fallback", "strike": 55100}],
        instrument="BANKNIFTY",
        truth_id="UTH-MISSING",
    )
    assert rows
    assert rows[0]["legacy_fallback_status"] == "DISABLED_VISIBLE_ONLY"
    assert rows[0]["central_truth_required"] is True
    assert rows[0]["execution_eligible"] is False
    assert rows[0]["truth_layer"] == "OPTION_CHAIN_DATA_TRUTH"


def test_legacy_fallback_status_scans_candidates():
    policy = UnifiedTruthLegacyFallbackPolicy()
    status = policy.build_status_rows({
        "decision_fusion": [{"source": "decision_summary_fallback", "instrument": "NIFTY"}],
        "unified_data_truth": [{"source": "central"}],
    })
    assert status["unified_legacy_fallback_removal_status"][0]["status"] == "LEGACY_FALLBACK_DISABLED"
    assert status["unified_legacy_fallback_disabled_rows"][0]["category"] == "decision_fusion"
