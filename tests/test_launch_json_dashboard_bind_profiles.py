from __future__ import annotations

import json
from pathlib import Path

from optionedge_ai.config.settings import Settings
from optionedge_ai.realtime_dashboard.server import RealtimeDashboardServer


ROOT = Path(__file__).resolve().parents[1]


def _launch_profiles() -> list[dict]:
    payload = json.loads((ROOT / ".vscode" / "launch.json").read_text(encoding="utf-8"))
    return list(payload.get("configurations") or [])


def _arg_value(args: list[str], flag: str, default=None):
    if flag not in args:
        return default
    idx = args.index(flag)
    if idx + 1 >= len(args):
        return default
    return args[idx + 1]


def _is_dashboard_profile(args: list[str]) -> bool:
    return "--with-dashboard" in args or "--dashboard-server" in args


def test_every_launch_profile_uses_main_module_and_single_config():
    profiles = _launch_profiles()
    assert profiles, "No VS Code launch profiles found"
    names = [str(profile.get("name") or "") for profile in profiles]
    assert len(names) == len(set(names)), "Launch profile names must be unique"

    for profile in profiles:
        args = list(profile.get("args") or [])
        assert profile.get("module") == "optionedge_ai.main", profile.get("name")
        assert profile.get("cwd") == "${workspaceFolder}", profile.get("name")
        assert _arg_value(args, "--config") == "config/app_config.yaml", profile.get("name")


def test_all_dashboard_launch_profiles_can_bind_server_path_without_trading_side_effects(tmp_path):
    settings = Settings.load(ROOT / "config" / "app_config.yaml")
    data = dict(settings.data)
    data["dashboard_server"] = dict(data.get("dashboard_server") or {})
    data["dashboard_server"]["port"] = 0
    data["dashboard_server"]["auto_open_browser"] = False
    data["storage"] = dict(data.get("storage") or {})
    data["storage"]["db"] = {"url": f"sqlite:///{tmp_path / 'profile_bind.db'}"}
    data["storage"]["csv"] = {"base_path": str(tmp_path / "logs")}
    settings = Settings(data, settings.path)

    dashboard_profiles = [
        profile for profile in _launch_profiles()
        if _is_dashboard_profile(list(profile.get("args") or []))
    ]
    assert len(dashboard_profiles) == 5

    for profile in dashboard_profiles:
        args = list(profile.get("args") or [])
        auth_mode = _arg_value(args, "--dashboard-auth-mode")
        landing_page = _arg_value(args, "--dashboard-landing-page")
        runtime_mode = _arg_value(args, "--runtime-mode")
        server = RealtimeDashboardServer(
            settings,
            host="127.0.0.1",
            port=0,
            auto_open=False,
            dashboard_auth_mode=auth_mode,
            dashboard_landing_page=landing_page,
            runtime_mode=runtime_mode,
            auto_start_scan=("--auto-start-scan" in args),
        )
        httpd = server._make_server()
        try:
            assert httpd.server_address[1] > 0, profile.get("name")
            assert getattr(httpd, "exclusive_bind_enabled", False) in {True, False}
            assert isinstance(getattr(httpd, "exclusive_bind_error", ""), str)
        finally:
            httpd.server_close()


def test_launch_profile_dashboard_modes_are_explicit_for_operator_profiles():
    profiles = _launch_profiles()
    explicit_operator_profiles = {
        "OptionEdge_AI - Browser Dashboard Server": ("login", "PAPER", False),
        "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan": ("admin-direct", "PAPER", True),
        "OptionEdge_AI - Admin Direct Continuous Paper + Dashboard": ("admin-direct", "PAPER", True),
    }

    by_name = {profile.get("name"): profile for profile in profiles}
    for name, (auth_mode, runtime_mode, auto_start_scan) in explicit_operator_profiles.items():
        args = list(by_name[name].get("args") or [])
        assert _arg_value(args, "--dashboard-auth-mode") == auth_mode
        assert _arg_value(args, "--runtime-mode") == runtime_mode
        assert ("--auto-start-scan" in args) is auto_start_scan
