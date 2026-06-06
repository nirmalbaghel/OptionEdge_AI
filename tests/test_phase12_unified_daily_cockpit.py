from __future__ import annotations

from pathlib import Path

from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.unified_daily_cockpit_page import COCKPIT_SECTION_IDS, render_unified_daily_cockpit_page
from optionedge_ai.realtime_dashboard.unified_cockpit import build_unified_daily_cockpit


def test_cockpit_page_registered_and_metadata():
    page = get_page_definition("commandcockpit")
    assert page is not None
    assert page.nav_group == "Command Center"
    assert page.title == "Unified Daily Trading Cockpit"
    assert page.data_contract_key == "unified_daily_cockpit"
    assert page.supports_selected_symbol is True
    assert "ADMIN" in page.required_roles
    assert "TRADER" in page.required_roles
    assert "VIEWER" in page.required_roles
    assert "DEVELOPER_SUPPORT" in page.required_roles


def test_cockpit_page_renders_action_banner_cards_guidance_and_drilldowns():
    html = render_dashboard_page("commandcockpit")
    assert "Unified Daily Trading Cockpit" in html
    assert "unifiedCockpitActionBanner" in html
    assert "unifiedCockpitCriticalCards" in html
    assert "unifiedCockpitGuidancePanel" in html
    assert "unifiedCockpitDrilldowns" in html
    for section_id in COCKPIT_SECTION_IDS:
        assert section_id in html
    for text in ("Market State", "Tradable Opportunity", "Strategy / Setup", "Active Position", "Risk & Capital", "Data/Broker Truth", "Runtime Health", "Alerts / Safety", "Backtest Truth", "Latency"):
        assert text in html or text.replace("&", "&amp;") in html
    for target in ("decisiontruth", "runtimecontrol", "configgovernance", "userrights"):
        assert f"data-target-page='{target}'" in html or f'data-target-page="{target}"' in html


def test_cockpit_empty_state_has_no_fake_zeros():
    payload = build_unified_daily_cockpit(
        selected_symbol="NIFTY",
        mode="PAPER",
        decisions=[],
        candidates=[],
        alerts=[],
        open_positions=[],
        trades=[],
        market_predictions=[],
        chart_events=[],
        backtest_reports=[],
        readiness_checks=[],
        capital_events=[],
        kpis={},
        data={},
    ).to_dict()
    assert payload["empty_state"]["is_empty"] is True
    assert payload["empty_state"]["fake_zeros"] is False
    assert payload["final_decision"] in {"RUNTIME_OFF", "DATA_MISSING"}
    html = render_unified_daily_cockpit_page(payload)
    assert "No fake zeros are shown" in html
    assert "latest_decision_truth" in html


def test_cockpit_payload_uses_published_snapshots_only_and_no_external_calls():
    payload = build_unified_daily_cockpit(
        selected_symbol="NIFTY",
        mode="PAPER",
        decisions=[{"instrument": "NIFTY", "status": "APPROVED", "selected_strategy": "bull_call_spread", "human_explanation": "All gates passed", "next_action": "Review order ticket", "data_truth_status": "REAL", "broker_truth_status": "SYNCED", "risk_status": "PASS", "timestamp": "2026-05-31T09:30:00"}],
        candidates=[{"instrument": "NIFTY", "tradable_opportunity_status": "TRADE_WORTHY", "selected_strategy": "bull_call_spread"}],
        alerts=[{"instrument": "NIFTY", "severity": "INFO", "message": "No critical alerts"}],
        open_positions=[{"instrument": "NIFTY", "status": "OPEN", "trade_id": "T1", "current_pnl": 1200, "protection_status": "ARMED"}],
        trades=[],
        market_predictions=[{"instrument": "NIFTY", "market_move_bias": "BULLISH"}],
        chart_events=[],
        backtest_reports=[{"instrument": "NIFTY", "backtest_mode": "REAL_OPTION_PREMIUM_BACKTEST"}],
        readiness_checks=[{"status": "PASS"}],
        capital_events=[],
        kpis={"available_capital": 100000, "used_capital": 2500, "risk_health_score": 87},
        data={"runtime_bindings": [{"runtime_status": "RUNNING", "runtime_session_id": "rt1", "trading_mode": "PAPER"}]},
    ).to_dict()
    assert payload["final_decision"] == "TRADE"
    assert payload["action_banner"]["data_truth"] == "REAL"
    assert payload["runtime_status"]["status"] == "RUNNING"
    assert payload["safety_contract"]["broker_kite_call"] is False
    assert payload["safety_contract"]["telegram_api_call"] is False
    assert payload["safety_contract"]["order_api_call"] is False
    assert payload["safety_contract"]["decision_recompute_from_dashboard"] is False
    assert len(payload["critical_cards"]) == 10


def test_old_command_center_pages_still_exist_in_dashboard_html():
    from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML

    assert "page-command" in DASHBOARD_HTML
    assert "page-position" in DASHBOARD_HTML or "page-positioncontrol" in DASHBOARD_HTML
    assert "page-decisiontruth" in DASHBOARD_HTML
    assert "runtimeControlPage" in DASHBOARD_HTML
    assert "page-configgovernance" in DASHBOARD_HTML
    assert "unifiedCockpitPage" in DASHBOARD_HTML


def test_renderer_does_not_import_broker_kite_telegram_or_decision_pipeline():
    source = Path("optionedge_ai/realtime_dashboard/page_renderers/unified_daily_cockpit_page.py").read_text(encoding="utf-8")
    forbidden_imports = ("kiteconnect", "KiteConnect", "DecisionPipeline", "telegram", "order_api")
    lowered_lines = [line.strip().lower() for line in source.splitlines() if line.strip().startswith(("import ", "from "))]
    import_blob = "\n".join(lowered_lines)
    for forbidden in forbidden_imports:
        assert forbidden.lower() not in import_blob
