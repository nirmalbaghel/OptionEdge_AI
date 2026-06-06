from __future__ import annotations

import hashlib
import re
from pathlib import Path

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, render_dashboard_page
from optionedge_ai.realtime_dashboard.page_renderers.decision_truth_page import EXPECTED_SECTION_IDS

EXPECTED_LAUNCH_HASH = "3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120"


def test_phase4_decision_truth_page_renderer_still_registered() -> None:
    page = get_page_definition("decisiontruth")
    assert page is not None
    assert page.renderer_name == "render_decision_truth_page"
    assert page.data_contract_key == "decision_truth_outputs"
    assert page.supports_selected_symbol is True
    assert page.supports_empty_state is True


def test_phase4_action_banner_guidance_and_branding_exist() -> None:
    html = render_dashboard_page("decisiontruth")
    assert "OptionEdge_AI · Institutional Decision Transparency" in html
    assert 'id="decisionTruthActionBanner"' in html
    assert "Final Decision" in html
    assert "Next Action" in html
    assert "Data Truth" in html
    assert "Backtest Truth" in html
    assert "Pricing Truth" in html
    assert 'id="decisionTruthGuidancePanel"' in html
    assert "No broker or Kite call from this page." in html
    assert "No decision recomputation from dashboard refresh." in html


def test_phase4_proxy_warning_and_empty_state_guidance_are_visible() -> None:
    html = render_dashboard_page("decisiontruth")
    assert 'id="decisionTruthProxyWarning"' in html
    assert "Index-proxy estimate only. This is not exact option premium P&amp;L." in html
    assert 'id="decisionTruthEmptyGuidance"' in html
    assert "No decision truth yet." in html
    assert "This page will not generate or invent values itself." in html


def test_phase4_required_section_ids_and_no_duplicate_dom_ids() -> None:
    html = render_dashboard_page("decisiontruth")
    for section_id in EXPECTED_SECTION_IDS:
        assert f'id="{section_id}"' in html
    ids = re.findall(r'id="([^"]+)"', html)
    assert len(ids) == len(set(ids))


def test_phase4_scoped_css_and_badge_classes_are_in_dashboard_shell() -> None:
    assert "Phase 4 Decision Truth UX Polish" in DASHBOARD_HTML
    assert ".dtjActionBanner" in DASHBOARD_HTML
    assert ".dtjModeBadge" in DASHBOARD_HTML
    assert "function renderDecisionTruthActionBanner" in DASHBOARD_HTML
    assert "EXECUTABLE_BID_ASK" in DASHBOARD_HTML
    assert "Index-proxy estimate only. This is not exact option premium P&L." in DASHBOARD_HTML


def test_phase4_old_dashboard_pages_still_exist() -> None:
    for old_page in (
        'page-command',
        'page-optionchainpro',
        'page-datebacktest',
        'page-backtestpro',
        'page-datatruthgate',
    ):
        assert f'id="{old_page}"' in DASHBOARD_HTML


def test_phase4_renderer_does_not_import_broker_kite_or_decision_pipeline() -> None:
    renderer_text = Path("optionedge_ai/realtime_dashboard/page_renderers/decision_truth_page.py").read_text(
        encoding="utf-8"
    )
    forbidden = (
        "KiteConnect",
        "LiveSnapshotProvider",
        "DecisionPipeline",
        "KiteTicker",
        "kiteconnect",
        "broker.get",
    )
    for token in forbidden:
        assert token not in renderer_text


def test_phase4_launch_json_preserved_exactly() -> None:
    digest = hashlib.sha256(Path(".vscode/launch.json").read_bytes()).hexdigest()
    assert digest == EXPECTED_LAUNCH_HASH
