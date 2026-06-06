from __future__ import annotations

import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.auth.login_page import render_login_page

ROOT = Path(__file__).resolve().parents[1]


def test_login_page_daily_fields_only_and_registration_static_setup():
    html = render_login_page(first_admin_bootstrap=True, credential_vault_enabled=True)
    assert "Kite Access Code / Access Token" in html
    assert "Kite API Key" in html
    assert "Kite API Secret" in html
    assert "Telegram Bot Token" in html
    assert "Telegram Chat ID" in html
    assert "After login:" not in html
    assert "No raw main.py launch from browser login" not in html
    assert "Broker Selection" not in html
    # Static setup fields must belong to registration, not the login form.
    login_form = html.split("id='loginForm'", 1)[1].split("</form>", 1)[0]
    assert "Telegram Bot Token" not in login_form
    assert "Telegram Chat ID" not in login_form
    assert "Kite API Key" not in login_form
    assert "Kite API Secret" not in login_form
    assert "Login to Dashboard" in login_form


def test_login_page_uses_uploaded_logo_and_tool_description():
    html = render_login_page()
    assert "OptionEdge_AI" in html
    assert "Institutional-grade intelligence" in html
    assert "NSE Options Command Center" in html
    assert "data:image/png;base64," in html


def test_admin_direct_dashboard_launch_profile_exists_and_preserves_existing_profiles():
    launch = json.loads((ROOT / ".vscode" / "launch.json").read_text(encoding="utf-8"))
    names = {c.get("name") for c in launch.get("configurations", [])}
    assert "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan" in names
    assert "OptionEdge_AI - Continuous Paper + Browser Dashboard" in names
    assert "OptionEdge_AI - Refresh Zerodha Instruments" in names
    profile = next(c for c in launch["configurations"] if c.get("name") == "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan")
    assert profile["args"] == ["--config", "config/app_config.yaml", "--dashboard-server", "--dashboard-auth-mode", "admin-direct", "--dashboard-landing-page", "tradingwarroom", "--runtime-mode", "PAPER", "--auto-start-scan"]
    assert profile["justMyCode"] is False


def test_single_config_replaces_old_admin_dashboard_config_dependency():
    assert (ROOT / "config" / "app_config.yaml").exists()
    assert not (ROOT / "config" / "app_config_admin_dashboard.yaml").exists()
    launch_text = (ROOT / ".vscode" / "launch.json").read_text(encoding="utf-8")
    assert "app_config_admin_dashboard.yaml" not in launch_text
