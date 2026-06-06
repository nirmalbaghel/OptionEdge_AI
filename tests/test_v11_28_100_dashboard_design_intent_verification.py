from __future__ import annotations

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.auth.login_page import render_login_page


def test_v11_28_100_no_external_chart_cdn_dependency():
    assert "cdn.jsdelivr" not in DASHBOARD_HTML
    assert "window.Chart = window.Chart || function" in DASHBOARD_HTML
    assert "new Chart" in DASHBOARD_HTML


def test_v11_28_100_runtime_render_functions_exist():
    assert "function render(){" in DASHBOARD_HTML
    assert "async function refreshAll(){" in DASHBOARD_HTML
    assert "fetchJson('/api/summary?'" in DASHBOARD_HTML
    assert "const node=$(id); if(!node)return" in DASHBOARD_HTML


def test_v11_28_100_global_header_has_required_command_strip_items():
    required = [
        "OptionEdge_AI global command header",
        "oe-top-brand",
        "oeHeaderStatus",
        "oeHeadSpot",
        "oeHeadRegime",
        "oeHeadMode",
        "oeHeadDataTruth",
        "oeHeadBrokerTruth",
        "oeHeadRefresh",
        "autoRefreshToggle",
        "oeNotifyCount",
        "oeUserName",
        "oeUserRole",
    ]
    for token in required:
        assert token in DASHBOARD_HTML


def test_v11_28_100_design_tokens_cover_user_spec_colors_and_components():
    required = [
        "--oe-bg:#050b14",
        "--oe-sidebar:#06101d",
        "--oe-header:#050c16",
        "--oe-card:#0c1828",
        "--oe-border:#1d334d",
        "--oe-text:#e7eef8",
        "--oe-muted:#8fa3b8",
        "--oe-green:#43d463",
        "--oe-blue:#4b8dff",
        "--oe-amber:#f5c542",
        "--oe-red:#ff5252",
        "--oe-purple:#a76dff",
        "--oe-cyan:#3fd6ff",
        "oe-command-chip",
        "oe-warning-banner",
        "oe-terminal-timeline",
        "professionalGrid",
    ]
    for token in required:
        assert token in DASHBOARD_HTML


def test_v11_28_100_login_page_matches_dark_institutional_intent():
    html = render_login_page()
    required = [
        "OptionEdge_AI",
        "Institutional Decision Transparency",
        "Login & Start Runtime Session",
        "Create Account",
        "Username",
        "Password",
        "Broker Selection",
        "Access Code / Token",
        "Telegram Bot Token",
        "Telegram Chat ID",
        "config validation",
        "safe YAML update",
        "session runtime manager",
        "#050b14",
        "#07111d",
    ]
    for token in required:
        assert token in html
