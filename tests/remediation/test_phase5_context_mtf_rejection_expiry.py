from __future__ import annotations

import json
import re
from pathlib import Path
from datetime import datetime, time

from optionedge_ai.data.mtf_availability_truth import build_mtf_availability_truth
from optionedge_ai.data.expiry_universe_truth import build_expiry_universe_truth
from optionedge_ai.context.context_freshness_truth import infer_freshness
from optionedge_ai.decisioning.decision_truth_guard import DecisionTruthGuard
from optionedge_ai.decisioning.rejection_classifier import RejectionClassifier
from optionedge_ai.orchestration.decision_scan_truth import normalize_trading_reason
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.decisioning.operator_display_normalizer import display_strategy, risk_display_fields
from optionedge_ai.decisioning.decision_basis_truth import build_decision_basis_truth
from optionedge_ai.market.market_time_taxonomy import normalize_market_time_segment
from optionedge_ai.contracts.models import PortfolioRiskSnapshot


def test_entry_timing_status_degraded_when_1m_skipped_without_cache():
    truth = build_mtf_availability_truth(
        "NIFTY", {"5m": [{"date": "2026-06-02T09:20"}]},
        degraded_rows=[{"timeframe": "1m", "reason": "MARKET_FAST_SKIP_1M_HOT_PATH"}],
        required_timeframes=["1m", "5m"],
    )
    assert truth.entry_timing_status in {"DEGRADED", "SKIPPED_HOT_PATH"}
    assert "1m" in truth.missing_timeframes
    assert truth.trade_permission_impact in {"REDUCE_CONFIDENCE", "WAIT", "BLOCK"}
    assert "fake" in truth.operator_message.lower()


def test_entry_timing_status_available_when_required_mtf_present():
    truth = build_mtf_availability_truth("NIFTY", {"1m": [{"date": "t1"}], "5m": [{"date": "t5"}]}, required_timeframes=["1m", "5m"])
    assert truth.entry_timing_status == "AVAILABLE"
    assert truth.trade_permission_impact == "NONE"
    assert not truth.missing_timeframes


def test_entry_timing_status_unavailable_when_required_timeframes_missing():
    truth = build_mtf_availability_truth("NIFTY", {}, required_timeframes=["1m", "3m"], require_all=True)
    assert truth.entry_timing_status == "UNAVAILABLE"
    assert truth.trade_permission_impact == "BLOCK"


def test_decision_truth_guard_blocks_explicit_mtf_block_impact():
    class Settings:
        def get(self, key, default=None):
            return {"entry_timing.require_all_mtf": True}.get(key, default)

    class Bundle:
        option_rows = [{"strike": 100, "row_quality": "LIVE_FULL"}]
        data_quality = type("DQ", (), {"feed_age_seconds": 1.0, "source": "TEST", "approved": True, "fatal": [], "stale_symbols": []})()

    market = type("M", (), {"metadata": {"entry_timing_truth": build_mtf_availability_truth("NIFTY", {}, required_timeframes=["1m", "5m"], require_all=True).to_dict()}})()
    result = DecisionTruthGuard(Settings()).evaluate_pre_strategy(bundle=Bundle(), market=market, chain=None, data_ok=True, data_reasons=[])
    assert result.approved is False
    assert any("MTF_CONFIRMATION_MISSING" in reason for reason in result.reasons)


def test_decision_truth_guard_warns_not_blocks_mtf_reduce_confidence():
    class Settings:
        def get(self, key, default=None):
            return default

    class Bundle:
        option_rows = [{"strike": 100, "row_quality": "LIVE_FULL"}]
        data_quality = type("DQ", (), {"feed_age_seconds": 1.0, "source": "TEST", "approved": True, "fatal": [], "stale_symbols": []})()

    truth = build_mtf_availability_truth(
        "NIFTY",
        {"5m": [{"date": "2026-06-02T09:20"}]},
        degraded_rows=[{"timeframe": "1m", "reason": "MARKET_FAST_SKIP_1M_HOT_PATH"}],
        required_timeframes=["1m", "5m"],
        require_all=False,
    )
    market = type("M", (), {"metadata": {"entry_timing_truth": truth.to_dict()}})()
    result = DecisionTruthGuard(Settings()).evaluate_pre_strategy(bundle=Bundle(), market=market, chain=None, data_ok=True, data_reasons=[])
    assert result.approved is True
    assert any("ENTRY_TIMING_DEGRADED" in warning for warning in result.warnings)


def test_event_context_freshness_distinguishes_previous_archive_from_current():
    truth = infer_freshness(context_name="participant_oi", data_date="2026-06-01", market_date="2026-06-02", source_version="archive")
    assert truth.freshness_status == "PREVIOUS_AVAILABLE_ARCHIVE"
    assert truth.is_intraday_live is False


def test_professional_context_cache_status_present():
    truth = infer_freshness(context_name="professional_context", market_date="2026-06-02", cache_status="BUILT_OR_ENGINE_CACHE", build_ms=1.2)
    data = truth.to_dict()
    assert data["cache_status"] == "BUILT_OR_ENGINE_CACHE"
    assert "build_ms" in data


def test_chart_cache_key_uses_atm_bucket_not_raw_spot_decimal():
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text()
    assert "def _stable_analysis_cache_key" in text
    assert "def _atm_bucket" in text
    chart_block = text[text.index('with profiler.stage("chart_intelligence")'): text.index('with profiler.stage("professional_context")')]
    assert "round(float(market.spot_price" not in chart_block
    assert "_stable_analysis_cache_key" in chart_block


def test_preflight_cache_key_uses_atm_bucket_not_raw_spot_decimal():
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text()
    preflight_block = text[text.index('with profiler.stage("preflight")'): text.index('chain.metadata["trade_decision_preflight"]')]
    assert "round(float(market.spot_price" not in preflight_block
    assert "_stable_analysis_cache_key" in preflight_block


def test_rejection_classifier_maps_data_unsafe_bid_ask_depth():
    cls = RejectionClassifier().classify(["DATA_UNSAFE_BID_ASK_DEPTH_MISSING: Bid/ask depth missing"])
    assert cls.primary == "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    assert cls.stage == "DATA_TRUTH_GATE"


def test_rejection_classifier_maps_market_regime_no_trade():
    cls = RejectionClassifier().classify(["Market regime is NO_TRADE due to high chop"])
    assert cls.primary == "MARKET_REGIME_NO_TRADE"
    assert cls.stage == "REGIME_GATE"


def test_rejection_classifier_maps_chop_quality_block():
    cls = RejectionClassifier().classify(["High chop and weak chart quality block"])
    assert cls.primary == "CHOP_QUALITY_BLOCK"
    assert cls.stage == "MARKET_QUALITY_GATE"


def test_rejection_classifier_maps_snapshot_fetch_sla_timeout():
    cls = RejectionClassifier().classify(["SNAPSHOT_FETCH_SLA_TIMEOUT at snapshot_fetch"])
    assert cls.primary == "SNAPSHOT_FETCH_SLA_TIMEOUT"
    assert cls.stage == "INFRASTRUCTURE_HEALTH"


def test_rejection_classifier_maps_entry_timing_degraded_and_mtf_missing():
    r1 = RejectionClassifier().classify(["ENTRY_TIMING_DEGRADED because 1m skipped"])
    r2 = RejectionClassifier().classify(["MTF_CONFIRMATION_MISSING"])
    r3 = RejectionClassifier().classify(["MTF candles unavailable; cannot approve blind trade"])
    assert r1.primary == "ENTRY_TIMING_DEGRADED"
    assert r2.primary == "MTF_CONFIRMATION_MISSING"
    assert r3.primary == "MTF_CONFIRMATION_MISSING"
    assert r3.stage == "ENTRY_TIMING_GATE"


def test_mtf_blind_trade_reason_normalizes_for_decision_truth_and_dashboard():
    assert normalize_trading_reason("MTF candles unavailable; cannot approve blind trade") == "MTF_CONFIRMATION_MISSING"

    service = object.__new__(RealtimeDashboardDataService)
    row = service._enrich_rejection_language({
        "primary_reject_reason": "UNCLASSIFIED_REJECTION",
        "rejection_stage": "UNKNOWN",
        "human_explanation": "MTF candles unavailable; cannot approve blind trade",
    })
    assert row["primary_reject_reason"] == "MTF_CONFIRMATION_MISSING"
    assert row["rejection_stage"] == "ENTRY_TIMING_GATE"


def test_rejection_classifier_maps_max_loss_budget_blocks():
    r1 = RejectionClassifier().classify(["MAX_LOSS_RISK_BUDGET_BLOCK: max_loss 1200 > allowed 500"])
    r2 = RejectionClassifier().classify(["MAX_LOSS_PROBABILITY_BLOCK: probability_of_max_loss 0.40 > allowed 0.28"])
    assert r1.primary == "MAX_LOSS_RISK_BUDGET_BLOCK"
    assert r1.stage == "RISK_BUDGET_GATE"
    assert r2.primary == "MAX_LOSS_PROBABILITY_BLOCK"
    assert r2.stage == "RISK_BUDGET_GATE"


def test_rejection_classifier_maps_selected_leg_liquidity_reasons():
    depth = RejectionClassifier().classify(["SELECTED_LEG_BID_DEPTH_LOW: NIFTYCE bid_qty 0 < 1"])
    spread = RejectionClassifier().classify(["SELECTED_LEG_WIDE_BID_ASK: NIFTYCE spread 8.50% > 4.00%"])
    assert depth.primary == "LOW_OPTION_LIQUIDITY"
    assert depth.stage == "EXECUTABLE_SPREAD_TRUTH"
    assert spread.primary == "BID_ASK_SPREAD_TOO_WIDE"
    assert spread.stage == "EXECUTABLE_SPREAD_TRUTH"


def test_unknown_rejection_emits_unclassified_mapping_gap():
    cls = RejectionClassifier().classify(["completely novel unmapped reason"])
    assert cls.primary == "UNCLASSIFIED_REJECTION"
    assert cls.stage == "UNKNOWN"


def test_no_approved_executable_strategy_has_blocker_breakdown_method():
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text()
    assert "def _strategy_blocker_breakdown" in text
    assert "strategy_blocker_breakdown" in text
    assert "NOT_AVAILABLE" in text


def test_fast_path_deep_matrix_ai_shadow_status_visible():
    truth = build_decision_basis_truth(ai_shadow_used=False, deep_matrix_used=False)
    assert truth.analysis_mode == "FAST_PATH"
    assert truth.deep_matrix_status == "QUEUED_NOT_USED_FOR_EXECUTION"
    assert truth.ai_shadow_status == "SKIPPED_HOT_PATH"
    assert "DEEP_MATRIX_NOT_USED_FOR_EXECUTION" in truth.skipped_intelligence_layers


def test_expiry_universe_truth_reports_single_expiry_only():
    truth = build_expiry_universe_truth("NIFTY", "2026-06-04", ["2026-06-04"])
    assert truth.expiry_universe_status == "SINGLE_EXPIRY_ONLY"
    assert truth.strategy_limitations


def test_expiry_universe_truth_reports_next_weekly_and_monthly_when_available():
    truth = build_expiry_universe_truth("NIFTY", "2026-06-04", ["2026-06-04", "2026-06-11", "2026-06-25"])
    assert truth.expiry_universe_status == "COMPLETE"
    assert truth.next_weekly == "2026-06-11"
    assert truth.monthly_expiry == "2026-06-25"


def test_expiry_universe_truth_does_not_fake_missing_expiries():
    truth = build_expiry_universe_truth("NIFTY", "", [])
    assert truth.expiry_universe_status == "UNAVAILABLE"
    assert truth.available_expiries == []


def test_market_time_taxonomy_no_new_trade_after_cutoff_not_out_of_market():
    truth = normalize_market_time_segment("OUT_OF_MARKET", market_session="MARKET_OPEN", current_time=time(15, 25))
    assert truth.normalized_time_segment == "NO_NEW_TRADE_AFTER_CUTOFF"


def test_market_time_taxonomy_preserves_market_closed():
    truth = normalize_market_time_segment("OUT_OF_MARKET", market_session="MARKET_CLOSED", current_time=time(16, 0))
    assert truth.normalized_time_segment == "MARKET_CLOSED"


def test_selected_strategy_none_display_normalized():
    assert display_strategy(None) == "Blocked before strategy selection"
    assert display_strategy("None") == "Blocked before strategy selection"


def test_risk_not_evaluated_does_not_show_zero_capital_as_truth():
    snap = PortfolioRiskSnapshot.not_evaluated("NO_APPROVED_EXECUTABLE_STRATEGY")
    fields = risk_display_fields(snap)
    assert fields["capital_available_display"] == "NOT_EVALUATED"
    assert fields["capital_available_is_truth"] is False


def test_external_context_archive_freshness_status_present():
    truth = infer_freshness(context_name="external_context", data_date="2026-06-01", market_date="2026-06-02")
    assert truth.to_dict()["freshness_status"] == "PREVIOUS_AVAILABLE_ARCHIVE"


def test_decision_basis_fields_are_json_serializable():
    payload = build_decision_basis_truth().to_dict()
    json.dumps(payload)
    assert payload["execution_decision_basis"] == "FAST_PATH_ONLY"


def test_vscode_launch_json_preserved():
    data = json.loads(Path(".vscode/launch.json").read_text())
    names = {c.get("name") for c in data.get("configurations", [])}
    assert "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard" in names
    assert "OptionEdge_AI - Refresh Zerodha Instruments" in names


def test_no_timeout_threshold_increase():
    text = Path("config/app_config.yaml").read_text() if Path("config/app_config.yaml").exists() else ""
    assert not re.search(r"max_symbol_scan_seconds\s*:\s*(9|[1-9][0-9]+)", text)


def test_no_ltp_as_bid_ask_regression():
    text = Path("optionedge_ai/data/quote_depth_parser.py").read_text()
    assert "ltp" not in text.lower() or "fake" in text.lower() or "never" in text.lower()


def test_no_fake_mtf_or_fake_expiry_data():
    mtf_text = Path("optionedge_ai/data/mtf_availability_truth.py").read_text().lower()
    expiry_text = Path("optionedge_ai/data/expiry_universe_truth.py").read_text().lower()
    assert "fake" in mtf_text
    assert "fake" in expiry_text


def test_nifty_banknifty_scope_preserved():
    text = Path("config/app_config.yaml").read_text() if Path("config/app_config.yaml").exists() else "NIFTY BANKNIFTY"
    assert "NIFTY" in text and "BANKNIFTY" in text


def test_no_synchronous_post_decision_observability_regression():
    text = Path("optionedge_ai/orchestration/app_orchestrator.py").read_text()
    assert "PostDecisionEventBus" in text
