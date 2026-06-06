from __future__ import annotations

import argparse
import http.client
import json
from pathlib import Path

import yaml

from optionedge_ai.config.settings import Settings
from optionedge_ai.main import main
from optionedge_ai.realtime_dashboard.runtime_profile import build_dashboard_runtime_profile
from optionedge_ai.realtime_dashboard.server import RealtimeDashboardServer

ROOT = Path(__file__).resolve().parents[1]


def _launch() -> dict:
    return json.loads((ROOT / ".vscode" / "launch.json").read_text(encoding="utf-8"))


def _request(server: RealtimeDashboardServer, path: str):
    httpd = server._make_server()
    host, port = httpd.server_address
    import threading

    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection(host, port, timeout=5)
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read().decode("utf-8", errors="replace")
        conn.close()
        return resp.status, resp.getheader("Content-Type"), body
    finally:
        httpd.shutdown()
        httpd.server_close()
        thread.join(timeout=3)


def test_single_active_yaml_config_and_admin_config_deprecated():
    assert (ROOT / "config" / "app_config.yaml").exists()
    assert not (ROOT / "config" / "app_config_admin_dashboard.yaml").exists()
    deprecated = ROOT / "docs" / "deprecated_configs" / "app_config_admin_dashboard.deprecated.yaml"
    assert deprecated.exists()
    launch_text = (ROOT / ".vscode" / "launch.json").read_text(encoding="utf-8")
    assert "app_config_admin_dashboard.yaml" not in launch_text


def test_app_config_has_profile_based_runtime_defaults_without_overwriting_sections():
    data = yaml.safe_load((ROOT / "config" / "app_config.yaml").read_text(encoding="utf-8"))
    assert data["dashboard_auth"]["default_mode"] == "login"
    assert data["dashboard_auth"]["allow_admin_direct_profile"] is True
    assert data["runtime"]["default_mode"] == "PAPER"
    assert data["runtime"]["auto_start_scan_after_login"] is False
    assert data["runtime"]["auto_start_scan_for_admin_direct"] is True
    assert data["runtime"]["live_auto_start_allowed"] is False
    assert "risk" in data
    assert "notifications" in data
    assert "broker" in data


def test_vscode_profiles_use_same_config_and_expected_auth_modes():
    launch = _launch()
    names = {c.get("name") for c in launch.get("configurations", [])}
    assert "OptionEdge_AI - Continuous Paper + Browser Dashboard" in names
    assert "OptionEdge_AI - Refresh Zerodha Instruments" in names
    assert "OptionEdge_AI - Browser Dashboard Server" in names
    assert "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan" in names

    browser = next(c for c in launch["configurations"] if c.get("name") == "OptionEdge_AI - Browser Dashboard Server")
    assert browser["args"] == ["--config", "config/app_config.yaml", "--dashboard-server", "--dashboard-auth-mode", "login", "--dashboard-landing-page", "tradingwarroom", "--runtime-mode", "PAPER"]

    admin = next(c for c in launch["configurations"] if c.get("name") == "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan")
    assert admin["args"] == ["--config", "config/app_config.yaml", "--dashboard-server", "--dashboard-auth-mode", "admin-direct", "--dashboard-landing-page", "tradingwarroom", "--runtime-mode", "PAPER", "--auto-start-scan"]
    assert admin["justMyCode"] is False

    live = next(c for c in launch["configurations"] if c.get("name") == "OptionEdge_AI - Restricted Live Dry Run")
    assert "--auto-start-scan" not in live.get("args", [])
    assert "admin-direct" not in live.get("args", [])


def test_runtime_profile_blocks_live_auto_start_and_allows_admin_paper_request():
    settings = Settings.load(ROOT / "config" / "app_config.yaml")
    paper = build_dashboard_runtime_profile(settings, dashboard_auth_mode="admin-direct", runtime_mode="PAPER", auto_start_scan=True)
    assert paper.auth_mode == "admin-direct"
    assert paper.auto_start_allowed is True
    assert paper.scan_status == "AUTO PAPER REQUESTED"

    live = build_dashboard_runtime_profile(settings, dashboard_auth_mode="admin-direct", runtime_mode="LIVE", auto_start_scan=True)
    assert live.auto_start_allowed is False
    assert live.scan_status == "BLOCKED"
    assert live.auto_start_blocked_reason == "AUTO_START_BLOCKED_FOR_LIVE"

    login = build_dashboard_runtime_profile(settings, dashboard_auth_mode="login", runtime_mode="PAPER", auto_start_scan=False)
    assert login.scan_status == "STOPPED"
    assert login.auto_start_allowed is False


def test_cli_parser_exposes_profile_arguments(monkeypatch):
    seen = {}
    orig = argparse.ArgumentParser.add_argument

    def spy(self, *args, **kwargs):
        for a in args:
            if isinstance(a, str) and a.startswith("--"):
                seen[a] = kwargs
        return orig(self, *args, **kwargs)

    monkeypatch.setattr(argparse.ArgumentParser, "add_argument", spy)
    monkeypatch.setattr(argparse.ArgumentParser, "parse_args", lambda self: argparse.Namespace(refresh_instruments=True, refresh_context=False, config="config/app_config.yaml"))
    try:
        main()
    except SystemExit:
        pass
    assert seen["--dashboard-auth-mode"]["choices"] == ["login", "admin-direct", "disabled"]
    assert "--dashboard-landing-page" in seen
    assert seen["--runtime-mode"]["choices"] == ["PAPER", "LIVE"]
    assert "--auto-start-scan" in seen


def test_login_mode_browser_route_renders_login_and_api_returns_json():
    settings = Settings.load(ROOT / "config" / "app_config.yaml")
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="login", runtime_mode="PAPER")
    status, ctype, body = _request(server, "/dashboard")
    assert status == 200
    assert "text/html" in ctype
    assert "Login to Dashboard" in body
    assert "LOGIN_REQUIRED" not in body

    status, ctype, body = _request(server, "/api/summary")
    assert status == 401
    assert "application/json" in ctype
    payload = json.loads(body)
    assert payload["status"] == "LOGIN_REQUIRED"
    assert payload["auth_required"] is True


def test_admin_direct_route_renders_dashboard_and_runtime_status_is_admin():
    settings = Settings.load(ROOT / "config" / "app_config.yaml")
    server = RealtimeDashboardServer(settings, host="127.0.0.1", port=0, auto_open=False, dashboard_auth_mode="admin-direct", runtime_mode="PAPER", auto_start_scan=True)
    status, ctype, body = _request(server, "/dashboard")
    assert status == 200
    assert "text/html" in ctype
    assert "OptionEdge_AI Command Center" in body
    assert "Login to Dashboard" not in body
    assert "admin-direct" in body
    assert "AUTO PAPER REQUESTED" in body

    status, ctype, body = _request(server, "/api/auth/runtime-status")
    assert status == 200
    payload = json.loads(body)
    assert payload["auth_session_valid"] is True
    assert payload["runtime_profile"]["auth_mode"] == "admin-direct"
    assert payload["runtime_profile"]["auto_start_allowed"] is True


def test_dashboard_header_contains_runtime_profile_chips():
    from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML, render_dashboard_html

    assert "oeHeadAuthMode" in DASHBOARD_HTML
    assert "oeHeadScanStatus" in DASHBOARD_HTML
    assert "oeHeadKiteStatus" in DASHBOARD_HTML
    assert "oeHeadRefresh" in DASHBOARD_HTML
    assert "oeHeadClock" in DASHBOARD_HTML
    assert "{RUNTIME_PROFILE}" not in DASHBOARD_HTML
    injected = render_dashboard_html({"auth_mode": "admin-direct", "scan_status": "AUTO PAPER REQUESTED", "runtime_mode": "PAPER", "kite_token_source": "CONFIG TOKEN"})
    assert "admin-direct" in injected
    assert "AUTO PAPER REQUESTED" in injected
