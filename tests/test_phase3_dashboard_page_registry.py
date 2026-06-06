from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_registry import (
    DashboardPageDefinition,
    get_navigation_groups,
    get_page_definition,
    get_page_search_index,
    get_registered_dashboard_pages,
    render_dashboard_page,
    validate_page_registry,
)
from optionedge_ai.realtime_dashboard.page_renderers.decision_truth_page import (
    EXPECTED_SECTION_IDS,
)


EXPECTED_LAUNCH_HASH = "3ab49909925c23f5c34f7034e26b57f175d77ba58c3f51f770310d5b01b99120"


def test_page_registry_loads_and_decision_truth_page_is_registered() -> None:
    pages = get_registered_dashboard_pages()
    assert pages
    page = get_page_definition("decisiontruth")
    assert page is not None
    assert page.nav_group == "Decision & Risk"
    assert page.title == "Decision Truth Journey"
    assert page.renderer_name == "render_decision_truth_page"
    assert page.data_contract_key == "decision_truth_outputs"
    assert page.supports_selected_symbol is True
    assert page.supports_empty_state is True
    assert page.export_key == "decision_truth_journey"


def test_navigation_group_mapping_and_search_metadata_exist() -> None:
    groups = get_navigation_groups()
    assert "Decision & Risk" in groups
    assert any(page.page_id == "decisiontruth" for page in groups["Decision & Risk"])
    search_index = get_page_search_index()
    row = next(item for item in search_index if item["page_id"] == "decisiontruth")
    assert "late entry" in row["keywords"]
    assert "loss attribution" in row["aliases"]
    assert row["supports_selected_symbol"] is True


def test_duplicate_page_ids_are_detected() -> None:
    page = get_page_definition("decisiontruth")
    assert page is not None
    duplicate = DashboardPageDefinition(
        page_id=page.page_id,
        nav_group=page.nav_group,
        title="Duplicate",
        icon="x",
        renderer_name=page.renderer_name,
        data_contract_key=page.data_contract_key,
    )
    with pytest.raises(ValueError, match="Duplicate dashboard page_id"):
        validate_page_registry([page, duplicate])


def test_decision_truth_renderer_returns_required_section_ids_without_duplicate_ids() -> None:
    html = render_dashboard_page("decisiontruth")
    assert 'id="page-decisiontruth"' in html
    assert 'data-contract-key="decision_truth_outputs"' in html
    assert 'data-selected-symbol-supported="true"' in html
    assert 'data-empty-state-support="true"' in html
    for section_id in EXPECTED_SECTION_IDS:
        assert f'id="{section_id}"' in html
    ids = re.findall(r'id="([^"]+)"', html)
    assert len(ids) == len(set(ids))


def test_dashboard_shell_uses_registry_page_and_old_pages_still_exist() -> None:
    assert 'id="page-decisiontruth"' in DASHBOARD_HTML
    assert 'data-contract-key="decision_truth_outputs"' in DASHBOARD_HTML
    # Existing monolithic pages remain present; Phase 3 is additive/backward-compatible.
    for old_page in (
        'page-command',
        'page-optionchainpro',
        'page-datebacktest',
        'page-backtestpro',
        'page-datatruthgate',
    ):
        assert f'id="{old_page}"' in DASHBOARD_HTML


def test_dashboard_page_does_not_import_broker_or_decision_pipeline() -> None:
    registry_text = Path("optionedge_ai/realtime_dashboard/page_registry.py").read_text(encoding="utf-8")
    renderer_text = Path("optionedge_ai/realtime_dashboard/page_renderers/decision_truth_page.py").read_text(encoding="utf-8")
    joined = registry_text + "\n" + renderer_text
    forbidden = (
        "KiteConnect",
        "LiveSnapshotProvider",
        "DecisionPipeline",
        "KiteTicker",
        "kiteconnect",
    )
    for token in forbidden:
        assert token not in joined


def test_launch_json_preserved_exactly() -> None:
    launch_path = Path(".vscode/launch.json")
    assert launch_path.exists()
    digest = hashlib.sha256(launch_path.read_bytes()).hexdigest()
    assert digest == EXPECTED_LAUNCH_HASH
