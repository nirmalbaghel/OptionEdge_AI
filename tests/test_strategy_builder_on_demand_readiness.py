from __future__ import annotations

import json

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService, _matches_filters, _record_mode
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.scanner.strategy_workbench import ScannerStrategyWorkbench


def _service(tmp_path) -> RealtimeDashboardDataService:
    return RealtimeDashboardDataService(db_url=f"sqlite:///{tmp_path / 'empty.db'}", csv_base_path=str(tmp_path), dashboard_config={})


def test_strategy_builder_workbench_returns_readiness_and_latency_rows() -> None:
    pages = ScannerStrategyWorkbench().build_dashboard_pages(
        instrument="NIFTY",
        decisions=[{"instrument": "NIFTY", "status": "NO_TRADE", "mtf_gate_score": 70, "primary_reject_reason": "RISK_GATE_BLOCK"}],
        candidates=[{"instrument": "NIFTY", "selected_strategy": "bull_call_spread", "trade_quality_score": 80}],
        chart_events=[],
        predictions=[],
        scanner_events=[],
        backtest_reports=[],
        trades=[],
        data={
            "option_quotes": [{"instrument": "NIFTY", "tradingsymbol": "NIFTYCE", "bid": 100, "ask": 101, "bid_qty": 75, "ask_qty": 75, "source": "WEBSOCKET"}],
            "instrument_master_freshness": [{"instrument": "NIFTY", "status": "READY", "tradingsymbol": "NIFTYCE", "instrument_token": 123}],
            "risk_controls": [{"instrument": "NIFTY", "status": "BLOCK", "reason": "RISK_GATE_BLOCK"}],
            "decision_latency": [{"snapshot_read_ms": 8.5, "risk_gate_ms": 3.1, "total_hot_path_ms": 24.0, "source": "decision_latency"}],
        },
    )
    builder = pages["strategy_builder_backtest"]
    assert builder["readiness"]
    assert any(row["layer"] == "Selected-Leg Executable" and row["status"] == "READY" for row in builder["readiness"])
    assert any(row["layer"] == "Risk Readiness" and row["status"] == "BLOCKED" for row in builder["readiness"])
    assert any(row["layer"] == "total_hot_path_ms" for row in builder["latency"])


def test_strategy_builder_page_is_registered_and_renderable() -> None:
    definition = get_page_definition("strategybuilder")
    assert definition is not None
    assert definition.data_contract_key == "strategy_builder_backtest"
    api = get_dashboard_page_api_definition("strategybuilder")
    assert api is not None
    assert api.api_path == "/api/dashboard/page/strategybuilder"
    html = render_dashboard_page("strategybuilder", {})
    assert 'id="page-strategybuilder"' in html
    assert "strategyBuilderReadiness" in html
    assert "strategyBuilderLatency" in html


def test_strategy_builder_page_api_returns_source_manifest_and_rendered_html(tmp_path) -> None:
    quotes = tmp_path / "option_quotes"
    quotes.mkdir()
    (quotes / "option_quotes_2026-06-04.csv").write_text(
        "timestamp,instrument,mode,tradingsymbol,bid,ask,bid_qty,ask_qty,source\n"
        "2026-06-04T09:20:00,NIFTY,PAPER,NIFTYCE,100,101,75,75,WEBSOCKET\n",
        encoding="utf-8",
    )
    latency = tmp_path / "decision_latency"
    latency.mkdir()
    (latency / "decision_latency_2026-06-04.csv").write_text(
        "timestamp,instrument,mode,snapshot_read_ms,total_hot_path_ms,source\n"
        "2026-06-04T09:20:00,NIFTY,PAPER,9,25,decision_latency\n",
        encoding="utf-8",
    )
    service = _service(tmp_path)
    page = service.dashboard_page_payload("strategybuilder", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=50)
    assert page["status"] == "OK"
    assert page["data_contract_key"] == "strategy_builder_backtest"
    assert page["source_manifest"]["data_status"] == "DATA_AVAILABLE"
    assert page["payload"]["readiness"]
    assert page["payload"]["latency"]
    assert "strategyBuilderReadiness" in page["rendered_html"]
    assert page["broker_kite_call"] is False
    assert page["decision_recompute_from_dashboard"] is False


def test_dashboard_shell_contains_strategy_builder_enhancement_hooks() -> None:
    assert "strategyBuilderReadiness" in DASHBOARD_HTML
    assert "strategyBuilderLatency" in DASHBOARD_HTML
    assert "renderStrategyBuilderPageEnhancements" in DASHBOARD_HTML
    assert "strategybuilder:['strategyBuilder'" in DASHBOARD_HTML


def test_dashboard_mode_filter_does_not_treat_live_snapshot_source_as_live_execution_mode() -> None:
    row = {
        "timestamp": "2026-06-05T09:20:00",
        "instrument": "NIFTY",
        "status": "WARM_STATE_READY",
        "source": "LiveSnapshotProvider.get_snapshot",
        "active_mode": "UNKNOWN",
        "paper_live_scope": "PAPER_AND_LIVE_SAME_ATOMICITY_CONTRACT",
    }
    assert _record_mode(row) == ""
    assert _matches_filters(row, "2026-06-05", "2026-06-05", "PAPER", "NIFTY") is True


def test_professional_latency_architecture_page_is_registered_and_renderable() -> None:
    definition = get_page_definition("professionallatency")
    assert definition is not None
    assert definition.nav_group == "REPORTS & EXPORTS"
    assert definition.data_contract_key == "professional_latency_architecture"
    api = get_dashboard_page_api_definition("professionallatency")
    assert api is not None
    assert api.api_path == "/api/dashboard/page/professionallatency"
    html = render_dashboard_page("professionallatency", {"latency_report": {"metrics": [], "layer_assessments": []}})
    assert 'id="professionalLatencyArchitecturePage"' in html
    assert "professionalLatencyMetrics" in html
    assert "professionalLatencyLayers" in html


def test_professional_latency_architecture_page_api_uses_published_latency_rows(tmp_path) -> None:
    latency = tmp_path / "decision_latency"
    latency.mkdir()
    (latency / "decision_latency_2026-06-04.csv").write_text(
        "timestamp,instrument,mode,snapshot_read_ms,readiness_gate_ms,strategy_ms,risk_gate_ms,total_hot_path_ms,quote_age_ms,selected_leg_age_ms,option_chain_age_ms,candle_5m_age_ms,position_age_ms,broker_truth_age_ms,snapshot_consistency_status\n"
        "2026-06-04T09:20:00,NIFTY,PAPER,8,4,20,5,55,30,35,40,60,10,12,PASS\n",
        encoding="utf-8",
    )
    scan = tmp_path / "scan_performance"
    scan.mkdir()
    (scan / "scan_performance_2026-06-04.csv").write_text(
        "timestamp,instrument,mode,dashboard_queue_lag_ms,audit_queue_lag_ms,repair_queue_lag_ms,alert_queue_lag_ms,rest_latency_ms,rest_failure_rate,circuit_state,retry_dedupe_count,broker_paper_sync_status,fill_verification,protection_verification,orphan_position_status\n"
        "2026-06-04T09:20:01,NIFTY,PAPER,0,0,0,0,0,0,CLOSED,0,SYNCED,VERIFIED,VERIFIED,NONE\n",
        encoding="utf-8",
    )
    service = _service(tmp_path)
    page = service.dashboard_page_payload("professionallatency", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=50)
    assert page["status"] == "OK"
    assert page["data_contract_key"] == "professional_latency_architecture"
    assert page["source_manifest"]["data_status"] == "DATA_AVAILABLE"
    assert page["payload"]["broker_kite_call"] is False
    assert page["payload"]["decision_recompute_from_dashboard"] is False
    metrics = {row["metric"]: row for row in page["payload"]["metrics"]}
    assert metrics["snapshot_read_ms"]["status"] == "PUBLISHED"
    assert metrics["snapshot_consistency_status"]["latest"] == "PASS"
    assert "professionalLatencyArchitecturePage" in page["rendered_html"]


def test_professional_latency_page_uses_real_published_sources_without_decision_latency_file(tmp_path) -> None:
    scan = tmp_path / "scan_performance"
    scan.mkdir()
    (scan / "scan_performance_2026-06-05.csv").write_text(
        "timestamp,instrument,mode,stage_timings_ms.snapshot_read_ms,stage_timings_ms.pre_strategy_truth,stage_timings_ms.strategy_factory,stage_timings_ms.risk_approval,stage_timings_ms.final_truth,stage_timings_ms.decision_pipeline_total_ms,publisher_metrics.dashboard_queue_lag_ms,publisher_metrics.audit_queue_lag_ms,publisher_metrics.alert_queue_lag_ms,repair_queue_metrics.repair_queue_lag_ms,repair_queue_metrics.repair_deduped,repair_queue_metrics.repair_circuit_states.BROKER_TRUTH.state,recovery_status,broker_reconciled,open_position_count,orphan_state_count,order_status_age_sec\n"
        "2026-06-05T09:20:00,NIFTY,PAPER,5,2,11,4,1,80,0,0,0,9,0,CLOSED,RECOVERY_READY,True,0,0,0\n",
        encoding="utf-8",
    )
    warm = tmp_path / "warm_state_preparation"
    warm.mkdir()
    (warm / "warm_state_preparation_2026-06-05.csv").write_text(
        "timestamp,instrument,mode,diagnostics.prepared_state.freshness_ages_ms.quote_age_ms,diagnostics.prepared_state.freshness_ages_ms.selected_leg_age_ms,diagnostics.prepared_state.freshness_ages_ms.option_chain_age_ms,diagnostics.prepared_state.freshness_ages_ms.candle_5m_age_ms,diagnostics.prepared_state.freshness_ages_ms.position_age_ms,diagnostics.prepared_state.freshness_ages_ms.broker_truth_age_ms\n"
        "2026-06-05T09:19:59,NIFTY,PAPER,40,45,50,60,20,25\n",
        encoding="utf-8",
    )
    repair = tmp_path / "api_repair_worker"
    repair.mkdir()
    (repair / "api_repair_worker_2026-06-05.csv").write_text(
        "timestamp,instrument,mode,status,elapsed_ms,scheduler_metrics.repair_completed,scheduler_metrics.repair_failed,scheduler_metrics.repair_deduped,scheduler_metrics.repair_circuit_states.BROKER_TRUTH.state\n"
        "2026-06-05T09:20:01,NIFTY,PAPER,API_REPAIR_WORKER_DRAIN_COMPLETED,17,1,0,0,CLOSED\n",
        encoding="utf-8",
    )
    truth = tmp_path / "decision_truth"
    truth.mkdir()
    (truth / "decision_truth_2026-06-05.jsonl").write_text(
        json.dumps(
            {
                "timestamp": "2026-06-05T09:20:00",
                "instrument": "NIFTY",
                "mode": "PAPER",
                "decision_snapshot_envelope": {
                    "snapshot_consistency_status": "PASS",
                    "missing_layers": [],
                    "degraded_layers": [],
                    "hard_block_layers": [],
                },
                "fill_verification_status": "NO_EXECUTION_DECISIONS",
                "protection_status": "NO_EXECUTION_DECISIONS",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    service = _service(tmp_path)
    page = service.dashboard_page_payload("professionallatency", "2026-06-05", "2026-06-05", "PAPER", "NIFTY", limit=50)
    assert page["status"] == "OK"
    assert page["source_manifest"]["missing_categories"] == []
    assert "decision_latency" in page["source_manifest"]["optional_missing_categories"]
    assert page["payload"]["status"] == "LATENCY_EVIDENCE_COMPLETE"
    assert page["payload"]["missing_metrics"] == []
    assert "professionalLatencyGapDiagnostics" in page["rendered_html"]
