import json
from datetime import date, timedelta
from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.page_registry import (
    get_page_definition,
    get_registered_dashboard_pages,
    render_dashboard_page,
)


def _service(tmp_path: Path) -> RealtimeDashboardDataService:
    return RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path / 'optionedge_test.db'}",
        csv_base_path=str(tmp_path),
        dashboard_config={"payload_cache_ttl_seconds": 5},
    )


def _write_jsonl(base: Path, category: str, rows: list[dict]) -> None:
    folder = base / category
    folder.mkdir(parents=True, exist_ok=True)
    with (folder / f"{category}.jsonl").open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row) + "\n")


def test_paper_market_day_validation_page_is_registered_and_bound():
    definition = get_page_definition("papermarketvalidation")
    assert definition is not None
    assert definition.nav_group == "REPORTS & EXPORTS"
    assert definition.data_contract_key == "paper_market_day_validation"

    api = get_dashboard_page_api_definition("papermarketvalidation")
    assert api is not None
    assert api.api_path == "/api/dashboard/page/papermarketvalidation"
    assert api.safety_contract["broker_kite_call"] is False

    page_html = render_dashboard_page("papermarketvalidation")
    assert 'id="page-papermarketvalidation"' in page_html
    assert "paperValidationStart" in page_html
    assert "Download CSV" in page_html

    assert "renderPaperMarketDayValidationPage" in DASHBOARD_HTML
    assert "downloadPaperValidationCsv" in DASHBOARD_HTML
    assert "papermarketvalidation','Paper Market-Day Validation" in DASHBOARD_HTML


def test_paper_market_day_validation_payload_summarizes_paper_evidence(tmp_path):
    day = "2026-06-04"
    _write_jsonl(tmp_path, "decision_summary", [
        {
            "timestamp": f"{day}T09:25:00",
            "instrument": "NIFTY",
            "mode": "PAPER",
            "status": "APPROVED",
            "selected_strategy": "BULL_CALL_SPREAD",
            "trade_quality_score": 86,
        },
        {
            "timestamp": f"{day}T10:05:00",
            "instrument": "NIFTY",
            "mode": "PAPER",
            "status": "NO_TRADE",
            "primary_reject_reason": "QUOTE_STALE selected leg bid/ask depth incomplete",
            "rejection_stage": "DATA_TRUTH",
            "trade_quality_score": 78,
        },
        {
            "timestamp": f"{day}T10:35:00",
            "instrument": "NIFTY",
            "mode": "PAPER",
            "status": "NO_TRADE",
            "primary_reject_reason": "SCAN_TIMEOUT deadline exceeded",
            "rejection_stage": "LATENCY_SLA",
            "trade_quality_score": 81,
        },
    ])
    _write_jsonl(tmp_path, "trade_candidates", [
        {
            "timestamp": f"{day}T10:10:00",
            "instrument": "NIFTY",
            "mode": "PAPER",
            "eligibility_status": "REJECTED",
            "candidate_strategy": "BEAR_PUT_SPREAD",
            "final_trade_score": 82,
            "primary_reject_reason": "MTF confirmation missing",
            "rejection_stage": "ENTRY_TIMING_GATE",
        }
    ])
    _write_jsonl(tmp_path, "executions", [
        {"timestamp": f"{day}T09:26:00", "instrument": "NIFTY", "mode": "PAPER", "status": "EXECUTED", "trade_id": "PAPER-1"}
    ])
    _write_jsonl(tmp_path, "trades", [
        {
            "trade_date": day,
            "instrument": "NIFTY",
            "mode": "PAPER",
            "status": "CLOSED",
            "trade_id": "PAPER-1",
            "strategy": "BULL_CALL_SPREAD",
            "net_pnl": 1200,
            "max_loss": 600,
        },
        {
            "trade_date": day,
            "instrument": "NIFTY",
            "mode": "PAPER",
            "status": "CLOSED",
            "trade_id": "PAPER-2",
            "strategy": "BULL_CALL_SPREAD",
            "net_pnl": -400,
            "max_loss": 500,
        },
    ])
    _write_jsonl(tmp_path, "decision_latency", [
        {"timestamp": f"{day}T10:35:00", "instrument": "NIFTY", "mode": "PAPER", "stage": "SCAN_CORE", "duration_ms": 2450, "reason": "TIMEOUT"}
    ])
    _write_jsonl(tmp_path, "data_truth", [
        {"timestamp": f"{day}T10:05:00", "instrument": "NIFTY", "mode": "PAPER", "status": "BLOCKED", "approved": False, "reason": "STALE_QUOTE", "quote_age_seconds": 9.2, "depth_available": False}
    ])
    _write_jsonl(tmp_path, "partial_exit", [
        {"timestamp": f"{day}T12:00:00", "instrument": "NIFTY", "mode": "PAPER", "trade_id": "PAPER-1", "event_type": "PARTIAL_EXIT"}
    ])

    payload = _service(tmp_path).dashboard_payload(day, day, "PAPER", "NIFTY")
    report = payload["dashboard_pages"]["paper_market_day_validation"]
    summary = report["summary"][0]

    assert summary["total_scans"] == 3
    assert summary["approved_trade_count"] == 1
    assert summary["actual_paper_trades"] == 2
    assert summary["no_trade_count"] == 2
    assert summary["scan_timeout_or_latency_breach_count"] >= 1
    assert summary["data_stale_or_incomplete_count"] >= 1
    assert summary["paper_net_pnl"] == 800.0
    assert report["trade_performance"][0]["average_r"] > 0
    assert any(row["responsible_gate"] == "DATA_TRUTH_GATE" for row in report["responsible_gate_breakdown"])
    assert any(row.get("tuning_needed") == "REVIEW" for row in report["missed_opportunity_review"])
    assert report["download_rows"]
    assert report["safety_contract"]["order_api_call"] is False


def test_all_registered_dashboard_pages_hard_dry_run_for_tomorrow(tmp_path):
    service = _service(tmp_path)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    for page in get_registered_dashboard_pages():
        envelope = service.dashboard_page_payload(page.page_id, tomorrow, tomorrow, "PAPER", "NIFTY", limit=5)
        assert envelope["status"] == "OK", page.page_id
        assert envelope["page_id"] == page.page_id
        assert envelope["data_contract_key"] == page.data_contract_key
        assert envelope["broker_kite_call"] is False
        assert envelope["telegram_api_call"] is False
        assert envelope["order_api_call"] is False
        assert envelope["decision_recompute_from_dashboard"] is False
        assert envelope["runtime_start_from_dashboard"] is False
        assert envelope["safety_contract"]["broker_kite_call"] is False
