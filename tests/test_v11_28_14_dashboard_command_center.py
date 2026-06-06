from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.excel_report import DashboardExcelReportBuilder
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


REQUIRED_PAGES = [
    "whytrade",
    "approvalqueue",
    "smallcapital",
    "marketmood",
    "bestsetup",
    "positioncontrol",
    "exitintel",
    "missedopportunity",
    "dailyrisk",
    "strategypro",
    "backtestpro",
    "telegramcontrol",
]


def test_dashboard_html_contains_new_command_center_pages():
    for page in REQUIRED_PAGES:
        assert f"page-{page}" in DASHBOARD_HTML
    assert "downloadDashboardPage" in DASHBOARD_HTML
    assert "renderInstitutionalPages" in DASHBOARD_HTML


def test_dashboard_payload_contains_institutional_pages_without_data(tmp_path):
    svc = RealtimeDashboardDataService(
        db_url=f"sqlite:///{tmp_path/'missing.db'}",
        csv_base_path=str(tmp_path / "logs"),
    )
    payload = svc.dashboard_payload("2026-05-25", "2026-05-25", None, None)
    pages = payload["dashboard_pages"]
    for key in [
        "why_trade",
        "approval_queue",
        "small_capital",
        "market_mood",
        "best_setup",
        "position_control",
        "exit_intelligence",
        "missed_opportunity",
        "daily_risk",
        "strategy_performance",
        "backtest_replay_pro",
        "telegram_control",
    ]:
        assert key in pages
        assert isinstance(pages[key], dict)


def test_excel_report_includes_institutional_page_sheets():
    summary = {
        "kpis": {},
        "tables": {},
        "charts": {},
        "system_status": {},
        "prediction_overview": {},
        "dashboard_pages": {
            "why_trade": {"summary": [{"system_decision": "WAIT"}]},
            "approval_queue": {"pending": [{"status": "No pending"}]},
            "small_capital": {"summary": [{"rule": "Naked Selling", "status": "BLOCKED"}]},
            "market_mood": {"summary": [{"market_type": "STRONG_BULLISH"}]},
            "best_setup": {"summary": [{"current_best_setup": "Bull Call Spread"}]},
            "position_control": {"positions": [{"status": "No open position"}]},
            "exit_intelligence": {"summary": [{"exit_suggestion": "HOLD"}]},
            "missed_opportunity": {"summary": [{"verdict": "Review"}]},
            "daily_risk": {"summary": [{"net_pnl": 0}]},
            "strategy_performance": {"summary": [{"strategy": "ALL"}]},
            "backtest_replay_pro": {"summary": [{"status": "NO_DATA"}]},
            "telegram_control": {"summary": [{"telegram": "NO_DELIVERY_LOG_YET"}]},
        },
    }
    body = DashboardExcelReportBuilder().build(summary, {}, {"start": "2026-05-25"})
    assert body.startswith(b"PK")
    assert len(body) > 10000
