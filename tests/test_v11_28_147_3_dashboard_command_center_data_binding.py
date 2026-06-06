from __future__ import annotations

import importlib
import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.command_center_data_binding import CommandCenterDataBindingAdapter
from optionedge_ai.realtime_dashboard.html_page import render_dashboard_html


def sample_summary() -> dict:
    return {
        "generated_at": "2026-06-03T14:48:14",
        "filters": {"start": "2026-06-03", "end": "2026-06-03", "mode": "ALL", "instrument": "ALL"},
        "dashboard_visibility_health": {"status": "VISIBLE_DATA_AVAILABLE", "total_rows_loaded": 965},
        "system_status": {"market_session": "OPEN", "health": "DEGRADED", "kill_switch": "OFF"},
        "selected_market_ticker": {"instrument": "NIFTY", "source": "WAITING_FOR_LIVE_SCAN", "last_price": "—"},
        "command_center": {
            "scanner_latest": [],
            "indicator_latest": [],
            "fusion_latest": [],
            "risk_latest": [],
            "observability_latest": [],
            "open_positions": [],
            "critical_alerts": [],
        },
        "tables": {
            "recent_decisions": [
                {
                    "timestamp": "2026-06-03T14:47:09",
                    "instrument": "NIFTY",
                    "status": "NO_TRADE",
                    "primary_reject_reason": "SCAN_TIMEOUT: NIFTY symbol scan exceeded 8.0s at stage snapshot_fetch",
                    "rejection_stage": "SCAN_SLA_WATCHDOG",
                    "selected_strategy_display": "Blocked before strategy selection",
                    "scan_health_truth.sla_status": "BREACHED",
                    "scan_health_truth.watchdog_triggered": "True",
                    "scan_health_truth.timeout_root_cause": "WATCHDOG_TRIGGERED:snapshot_fetch_in_progress_ms",
                    "scan_health_truth.true_longest_stage": "snapshot_fetch_in_progress_ms",
                },
                {
                    "timestamp": "2026-06-03T14:47:50",
                    "instrument": "BANKNIFTY",
                    "status": "NO_EXECUTION_POST_DECISION_COMPACT",
                    "primary_reject_reason": "NO_APPROVED_EXECUTABLE_STRATEGY",
                    "rejection_stage": "STRATEGY_SELECTION",
                    "selected_strategy_display": "bull_call_spread",
                    "final_score": "75.87",
                },
            ]
        },
        "dashboard_truth_consistency": {
            "status": "OK",
            "truth_rows": [
                {"symbol": "NIFTY", "data_truth_status": "NOT_EVALUATED_DUE_TO_TIMEOUT", "selected_strategy_display": "Blocked before strategy selection"}
            ],
        },
        "charts": {
            "scanner_opportunity_scores": [
                {"name": "NIFTY", "value": 0.0, "timestamp": "2026-06-03T14:47:09"},
                {"name": "BANKNIFTY", "value": 75.87, "timestamp": "2026-06-03T14:47:50"},
            ],
            "decision_confidence_timeline": [
                {"name": "NIFTY", "value": 0.0, "status": "NO_TRADE"},
                {"name": "BANKNIFTY", "value": 75.87, "status": "NO_EXECUTION_POST_DECISION_COMPACT"},
            ],
            "risk_control_counts": [
                {"name": "SCAN_TIMEOUT: NIFTY symbol scan exceeded 8.0s at stage snapshot_fetch", "value": 1},
                {"name": "NO_APPROVED_EXECUTABLE_STRATEGY", "value": 1},
            ],
            "trade_quality_scores": [{"name": "BANKNIFTY", "value": 0.0}],
            "instrument_tabs": [{"instrument": "BANKNIFTY", "decisions": 2}],
        },
    }


def test_command_center_arrays_populate_from_real_summary_rows() -> None:
    enriched = CommandCenterDataBindingAdapter().enrich_summary(sample_summary())
    cc = enriched["command_center"]
    assert cc["scanner_latest"]
    assert cc["fusion_latest"]
    assert cc["risk_latest"]
    assert cc["observability_latest"]
    assert cc["indicator_latest"]
    assert cc["binding_status"]["blank_dashboard_risk"] == "LOW"
    assert enriched["dashboard_render_health"]["render_risk"] == "LOW"


def test_next_action_mapping_for_scan_timeout_chop_and_no_strategy() -> None:
    adapter = CommandCenterDataBindingAdapter()
    actions = adapter.build_next_action_from_rejection_reason([
        {"instrument": "NIFTY", "primary_reject_reason": "SCAN_TIMEOUT: stage snapshot_fetch"},
        {"instrument": "BANKNIFTY", "primary_reject_reason": "CHOP_QUALITY_BLOCK"},
        {"instrument": "FINNIFTY", "primary_reject_reason": "NO_APPROVED_EXECUTABLE_STRATEGY"},
    ], [])
    joined = " ".join(a["next_action"] for a in actions)
    assert "hot-path latency" in joined
    assert "clean regime" in joined
    assert "executable spread" in joined


def test_adapter_does_not_mutate_source_payload_or_fabricate_prices() -> None:
    payload = sample_summary()
    before = json.dumps(payload, sort_keys=True)
    enriched = CommandCenterDataBindingAdapter().enrich_summary(payload)
    assert json.dumps(payload, sort_keys=True) == before
    text = json.dumps(enriched)
    assert "fake" not in text.lower()
    assert "hardcode" not in text.lower()
    assert enriched["command_center"]["market_context"][0]["last_price"] == "—"


def test_page_alias_and_frontend_binding_exist() -> None:
    html = render_dashboard_html({"landing_page": "tradingwarroom", "auth_mode": "admin-direct", "runtime_mode": "PAPER"})
    assert "tradingwarroom:'tradingwarroom'" in html
    assert "function renderTradingWarRoomPage" in html
    assert "warRoomMarketContext" in html
    assert "Command Center fallback binding active" in html


def test_import_smoke_for_dashboard_binding() -> None:
    for module in [
        "optionedge_ai.realtime_dashboard.command_center_data_binding",
        "optionedge_ai.realtime_dashboard.data_service",
        "optionedge_ai.realtime_dashboard.server",
    ]:
        importlib.import_module(module)
