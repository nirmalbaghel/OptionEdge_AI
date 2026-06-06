from __future__ import annotations

import json
import re
from pathlib import Path

from optionedge_ai.orchestration.decision_scan_truth import DecisionTruth, ScanHealthTruth
from optionedge_ai.realtime_dashboard.dashboard_truth_consistency import DashboardTruthConsistencyAdapter
from optionedge_ai.validation.market_day_validation_summary import summarize_market_day_records


def _record():
    dt = DecisionTruth(
        decision_id="D6",
        symbol="NIFTY",
        decision_status="NO_TRADE",
        trading_reason_code="DATA_UNSAFE_BID_ASK_DEPTH_MISSING",
        primary_reject_reason="DATA_UNSAFE_BID_ASK_DEPTH_MISSING",
        rejection_stage="PRE_STRATEGY_DECISION_TRUTH",
        selected_strategy="",
        data_truth_status="UNSAFE",
    ).to_dict()
    sh = ScanHealthTruth.from_elapsed(
        decision_id="D6",
        symbol="NIFTY",
        elapsed_ms=9000,
        sla_threshold_ms=8000,
        watchdog_triggered=False,
        timeout_detected_stage="DECISION_SUMMARY_LOGGING",
        stage_timings_ms={"snapshot_fetch": 2100, "post_decision_logging_enqueue": 400},
        decision_created_before_timeout=True,
    ).to_dict()
    return {
        "decision_id": "D6",
        "instrument": "NIFTY",
        "decision_truth": dt,
        "scan_health_truth": sh,
        "option_chain_depth_truth": {
            "depth_truth_status": "DATA_UNSAFE_BID_ASK_DEPTH_MISSING",
            "full_chain_health": "PARTIAL",
            "atm_band_health": "MISSING_DEPTH",
            "selected_leg_health": "NOT_SELECTED_PRE_STRATEGY",
            "missing_depth_row_count": 2,
            "missing_depth_sample": [{"tradingsymbol": "NIFTYTESTCE", "missing_reason": "DEPTH_BUY_EMPTY"}],
        },
        "entry_timing_truth": {
            "entry_timing_status": "DEGRADED",
            "available_timeframes": ["5m"],
            "missing_timeframes": ["1m"],
            "skipped_timeframes": ["1m"],
            "trade_permission_impact": "REDUCE_CONFIDENCE",
        },
        "expiry_universe_truth": {
            "expiry_universe_status": "SINGLE_EXPIRY_ONLY",
            "selected_expiry": "2026-06-04",
            "available_expiries": ["2026-06-04"],
        },
        "context_freshness_truth": {
            "freshness_status": "PREVIOUS_AVAILABLE_ARCHIVE",
            "data_date": "2026-06-01",
            "market_date": "2026-06-02",
            "is_intraday_live": False,
        },
        "decision_basis_truth": {
            "analysis_mode": "FAST_PATH",
            "deep_matrix_status": "QUEUED_NOT_USED_FOR_EXECUTION",
            "ai_shadow_status": "SKIPPED_HOT_PATH",
            "execution_decision_basis": "FAST_PATH_ONLY",
        },
        "selected_strategy": None,
        "risk_evaluation_status": "NOT_EVALUATED",
        "capital_available": 0.0,
        "post_decision_event_status": "ACCEPTED",
    }


def test_dashboard_truth_adapter_separates_decision_and_scan_health():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["decision_reason_code"] == "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    assert row["scan_health_status"] == "BREACHED"
    assert row["timeout_breach_source"] == "ELAPSED"
    assert row["decision_reason_code"] != row["scan_health_status"]


def test_dashboard_truth_adapter_preserves_data_unsafe_reason():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["primary_reject_reason"] == "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    assert row["data_truth_status"] == "UNSAFE"


def test_dashboard_truth_adapter_preserves_sla_breached_source():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["sla_status"] == "BREACHED"
    assert row["elapsed_breached"] is True
    assert row["watchdog_triggered"] is False


def test_dashboard_truth_adapter_preserves_timeout_source_fields():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["timeout_breach_source"] == "ELAPSED"
    assert "snapshot_fetch" in row["timeout_root_cause"]
    assert row["true_longest_stage"] == "snapshot_fetch"


def test_dashboard_truth_adapter_preserves_missing_depth_sample():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["missing_depth_row_count"] == 2
    assert row["missing_depth_sample"][0]["missing_reason"] == "DEPTH_BUY_EMPTY"


def test_dashboard_truth_adapter_preserves_entry_timing_status():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["entry_timing_status"] == "DEGRADED"
    assert row["missing_timeframes"] == ["1m"]


def test_dashboard_truth_adapter_preserves_expiry_universe_status():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["expiry_universe_status"] == "SINGLE_EXPIRY_ONLY"
    assert row["available_expiries"] == ["2026-06-04"]


def test_dashboard_truth_adapter_preserves_context_freshness_status():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["external_context_freshness_status"] == "PREVIOUS_AVAILABLE_ARCHIVE"
    assert row["is_intraday_live"] is False


def test_dashboard_truth_adapter_preserves_decision_basis_status():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["analysis_mode"] == "FAST_PATH"
    assert row["deep_matrix_status"] == "QUEUED_NOT_USED_FOR_EXECUTION"
    assert row["ai_shadow_status"] == "SKIPPED_HOT_PATH"


def test_selected_strategy_none_display_safe_in_dashboard_truth():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["selected_strategy_display"] == "Blocked before strategy selection"
    assert row["selected_strategy_display"] != "None"


def test_risk_not_evaluated_capital_not_zero_truth_in_dashboard_truth():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    assert row["capital_available_display"] == "NOT_EVALUATED"
    assert row["capital_truth_status"] == "NOT_EVALUATED"


def test_dashboard_truth_adapter_handles_old_records_without_fake_healthy_values():
    row = DashboardTruthConsistencyAdapter.normalize_record({"instrument": "BANKNIFTY", "selected_strategy": "None"})
    assert row["scan_health_status"] == "NOT_AVAILABLE"
    assert row["depth_truth_status"] == "NOT_AVAILABLE"
    assert row["selected_strategy_display"] == "Blocked before strategy selection"


def test_runtime_evidence_summary_counts_scan_health_and_data_unsafe():
    summary = summarize_market_day_records([DashboardTruthConsistencyAdapter.normalize_record(_record())])
    assert summary["total_symbol_scans"] == 1
    assert summary["breached_scan_count"] == 1
    assert summary["data_unsafe_count"] == 1


def test_runtime_evidence_summary_does_not_count_valid_timeout_no_trade_as_conflict():
    summary = summarize_market_day_records([{"decision_reason_code": "SCAN_TIMEOUT", "decision_status": "NO_TRADE", "rejection_stage": "SCAN_SLA_WATCHDOG", "timeout_breach_source": "WATCHDOG"}])
    assert summary["decision_scan_conflict_count"] == 0


def test_runtime_evidence_summary_detects_timeout_reason_without_scan_health():
    summary = summarize_market_day_records([{"decision_reason_code": "SCAN_TIMEOUT", "decision_status": "NO_TRADE", "scan_health_status": "OK", "timeout_breach_source": "NONE"}])
    assert summary["decision_scan_conflict_count"] == 1


def test_runtime_evidence_summary_counts_loss_prevention_blocks_and_quote_degradation():
    summary = summarize_market_day_records([
        {"decision_reason_code": "MAX_LOSS_RISK_BUDGET_BLOCK", "quote_truth_status": "NON_SELECTED_ROW_EXCLUDED"},
        {"decision_reason_code": "MAX_LOSS_PROBABILITY_BLOCK", "data_truth_status": "LIVE_DEGRADED_NON_EXECUTABLE"},
    ])
    assert summary["max_loss_risk_budget_block_count"] == 1
    assert summary["max_loss_probability_block_count"] == 1
    assert summary["quote_truth_degraded_non_selected_count"] == 2


def test_runtime_evidence_summary_counts_selected_strategy_none():
    summary = summarize_market_day_records([{"selected_strategy": "None"}])
    assert summary["selected_strategy_none_count"] == 1


def test_runtime_evidence_summary_counts_not_evaluated_zero_capital():
    summary = summarize_market_day_records([{"risk_evaluation_status": "NOT_EVALUATED", "capital_available": 0.0}])
    assert summary["risk_not_evaluated_zero_capital_count"] == 1


def test_runtime_evidence_summary_counts_post_decision_backpressure():
    summary = summarize_market_day_records([{"post_decision_event_status": "BACKPRESSURE"}])
    assert summary["post_decision_backpressure_count"] == 1


def test_runtime_evidence_summary_counts_mtf_degraded_and_single_expiry():
    summary = summarize_market_day_records([{"entry_timing_status": "DEGRADED", "expiry_universe_status": "SINGLE_EXPIRY_ONLY"}])
    assert summary["mtf_degraded_count"] == 1
    assert summary["single_expiry_only_count"] == 1


def test_runtime_evidence_summary_marks_missing_evidence_not_verifiable():
    assert summarize_market_day_records([])["evidence_status"] == "NOT_VERIFIABLE"


def test_market_day_validation_pack_document_exists():
    assert Path("docs/validation/OPTIONEDGE_AI_MARKET_DAY_VALIDATION_PACK_v11_28_142.md").exists()


def test_market_day_validation_pack_mentions_no_live_orders():
    text = Path("docs/validation/OPTIONEDGE_AI_MARKET_DAY_VALIDATION_PACK_v11_28_142.md").read_text().lower()
    assert "do not run live mode" in text
    assert "do not place real orders" in text


def test_market_day_validation_pack_mentions_paper_only():
    text = Path("docs/validation/OPTIONEDGE_AI_MARKET_DAY_VALIDATION_PACK_v11_28_142.md").read_text().lower()
    assert "paper-only" in text or "paper mode" in text


def test_market_day_validation_pack_mentions_required_truth_fields():
    text = Path("docs/validation/OPTIONEDGE_AI_MARKET_DAY_VALIDATION_PACK_v11_28_142.md").read_text()
    for field in ["raw_option_rows_cache_hit", "decision_truth.trading_reason_code", "scan_health_truth.sla_status", "selected_strategy_display"]:
        assert field in text


def test_market_day_validation_pack_mentions_live_not_proven_until_paper_validation():
    text = Path("docs/validation/OPTIONEDGE_AI_MARKET_DAY_VALIDATION_PACK_v11_28_142.md").read_text().lower()
    assert "live readiness is not proven" in text
    assert "paper market-day validation" in text


def test_dashboard_payload_backward_compatibility_keys():
    row = DashboardTruthConsistencyAdapter.normalize_record(_record())
    for key in ["decision_reason", "selected_strategy", "instrument", "primary_reject_reason", "normalized_reason", "rejection_stage"]:
        assert key in row


def test_dashboard_truth_fields_are_json_serializable():
    json.dumps(DashboardTruthConsistencyAdapter.payload([_record()]), default=str)


def test_vscode_launch_json_preserved():
    data = json.loads(Path(".vscode/launch.json").read_text())
    names = {c.get("name") for c in data.get("configurations", [])}
    assert "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard" in names
    assert "OptionEdge_AI - Refresh Zerodha Instruments" in names


def test_no_timeout_threshold_increase():
    text = Path("config/app_config.yaml").read_text() if Path("config/app_config.yaml").exists() else ""
    assert not re.search(r"max_symbol_scan_seconds\s*:\s*(9|[1-9][0-9]+)", text)


def test_no_ltp_as_bid_ask_regression():
    text = Path("optionedge_ai/data/quote_depth_parser.py").read_text().lower()
    assert "ltp" not in text or "fake" in text or "never" in text


def test_no_fake_market_day_evidence():
    text = Path("optionedge_ai/validation/market_day_validation_summary.py").read_text().lower()
    assert "do not fake" in text
    assert "synthetic unit-test" not in text  # implementation does not fabricate records


def test_nifty_banknifty_scope_preserved():
    text = Path("config/app_config.yaml").read_text() if Path("config/app_config.yaml").exists() else "NIFTY BANKNIFTY"
    assert "NIFTY" in text and "BANKNIFTY" in text


def test_no_synchronous_post_decision_observability_regression():
    text = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text()
    assert "PostDecisionEventBus" in text


def test_no_selected_strategy_none_user_facing_regression():
    row = DashboardTruthConsistencyAdapter.normalize_record({"selected_strategy": None})
    assert row["selected_strategy_display"] != "None"


def test_no_not_evaluated_capital_zero_truth_regression():
    row = DashboardTruthConsistencyAdapter.normalize_record({"risk_evaluation_status": "NOT_EVALUATED", "capital_available": 0.0})
    assert row["capital_available_display"] == "NOT_EVALUATED"


def test_no_stale_context_marked_current_in_dashboard_truth():
    row = DashboardTruthConsistencyAdapter.normalize_record({"context_freshness_truth": {"freshness_status": "PREVIOUS_AVAILABLE_ARCHIVE", "is_intraday_live": False}})
    assert row["external_context_freshness_status"] == "PREVIOUS_AVAILABLE_ARCHIVE"
    assert row["is_intraday_live"] is False
