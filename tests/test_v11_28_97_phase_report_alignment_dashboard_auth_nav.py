from __future__ import annotations

import re
from pathlib import Path

import yaml

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import render_dashboard_page


def test_phase_5_to_11_auth_config_blocks_are_declared_and_enabled() -> None:
    cfg = yaml.safe_load(Path("config/app_config.yaml").read_text(encoding="utf-8"))
    assert cfg["dashboard_auth"]["enabled"] is True
    assert cfg["dashboard_auth"]["require_auth_for_dashboard"] is True
    assert cfg["runtime_binding"]["enabled"] is True
    assert cfg["runtime_binding"]["default_mode"] == "PAPER"
    assert cfg["runtime_binding"]["allow_live_start"] is False
    assert cfg["credential_vault"]["enabled"] is True
    assert cfg["config_governance"]["enabled"] is True
    assert "dashboard_auth" in cfg["config_governance"]["protected_paths"]


def test_dashboard_uses_institutional_dark_theme_by_default() -> None:
    cfg = yaml.safe_load(Path("config/app_config.yaml").read_text(encoding="utf-8"))
    assert cfg["dashboard_server"]["theme_default"] == "dark"
    assert '<html lang="en" data-theme="dark">' in DASHBOARD_HTML


def test_every_sidebar_nav_item_has_matching_page_section() -> None:
    nav_pages = re.findall(r'class="navItem"[^>]*data-page="([^"]+)"', DASHBOARD_HTML)
    page_sections = re.findall(r'<section\s+id="page-([^"]+)"[^>]*class="[^"]*\bpage\b[^"]*"', DASHBOARD_HTML)
    missing = [page for page in nav_pages if page not in page_sections]
    assert missing == []


def test_registry_renderers_are_wrapped_for_legacy_show_page_contract() -> None:
    for page_id in ("strategyscenario", "backtestreplaytrust", "decisiontruth", "zoneoiflow", "userrights"):
        html = render_dashboard_page(page_id)
        assert f'id="page-{page_id}"' in html
        assert 'class="page' in html


def test_server_has_route_level_auth_guards_for_dashboard_apis_and_admin_users() -> None:
    server_text = Path("optionedge_ai/realtime_dashboard/server.py").read_text(encoding="utf-8")
    assert "def _dashboard_get_requires_auth" in server_text
    assert 'path.startswith("/api/dashboard")' in server_text
    assert '"/api/summary"' in server_text
    assert '"/api/date-backtest"' in server_text
    assert '"/api/dashboard-report"' in server_text
    assert 'record = self._current_auth_record()\n                        if auth_config.enabled' in server_text
    assert 'role = record.role if record else "ADMIN"' in server_text
    assert 'q.get("role", "VIEWER")' not in server_text
