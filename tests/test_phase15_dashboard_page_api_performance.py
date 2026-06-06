import re
from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.page_api import (
    DashboardLatencyProfiler,
    build_page_payload_envelope,
    clamp_limit,
    get_dashboard_page_api_definition,
    get_dashboard_page_api_registry,
    lazy_loading_metadata,
)
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, get_registered_dashboard_pages, render_dashboard_page


def make_service(tmp_path):
    db = tmp_path / "empty.db"
    return RealtimeDashboardDataService(db_url=f"sqlite:///{db}", csv_base_path=str(tmp_path), dashboard_config={})


def dashboard_page_ids_from_html():
    page_ids = set()
    for pattern in (
        r"data-page=[\"']([a-zA-Z0-9_-]+)[\"']",
        r"showPage\([\"']([a-zA-Z0-9_-]+)[\"']\)",
        r"id=[\"']page-([a-zA-Z0-9_-]+)[\"']",
    ):
        page_ids.update(match.group(1).lower() for match in re.finditer(pattern, DASHBOARD_HTML))
    return page_ids


def test_page_api_registry_contains_required_registry_backed_pages():
    registry = get_dashboard_page_api_registry()
    for page_id in ["commandcockpit", "decisiontruth", "executiontruth", "positionrisk", "runtimecontrol", "configgovernance"]:
        assert page_id in registry
        definition = registry[page_id]
        assert definition.api_path == f"/api/dashboard/page/{page_id}"
        assert definition.data_contract_key
        assert definition.lazy_load_enabled is True
        assert definition.safety_contract["broker_kite_call"] is False
        assert definition.safety_contract["telegram_api_call"] is False
        assert definition.safety_contract["order_api_call"] is False
        assert definition.safety_contract["decision_recompute_from_dashboard"] is False


def test_every_dashboard_html_page_id_is_registry_backed():
    html_page_ids = dashboard_page_ids_from_html()
    registry_ids = {page.page_id for page in get_registered_dashboard_pages()}
    assert len(html_page_ids) >= 65
    assert html_page_ids - registry_ids == set()


def test_every_registered_page_has_page_specific_api_path():
    registry = get_dashboard_page_api_registry()
    for page in get_registered_dashboard_pages():
        api = registry.get(page.page_id)
        assert api is not None, page.page_id
        assert api.api_path == f"/api/dashboard/page/{page.page_id}"
        assert api.data_contract_key == page.data_contract_key


def test_page_payload_envelope_includes_required_metadata_and_row_limit_clamp():
    definition = get_dashboard_page_api_definition("executiontruth")
    assert definition is not None
    limit, clamped = clamp_limit(definition.max_row_limit + 5000, definition)
    assert clamped is True
    assert limit == definition.max_row_limit
    payload = {"rows": [{"id": i} for i in range(definition.max_row_limit + 5)]}
    envelope = build_page_payload_envelope(
        page_id="executiontruth",
        payload=payload,
        selected_symbol="NIFTY",
        mode="PAPER",
        start="2026-05-31",
        end="2026-05-31",
        requested_limit=definition.max_row_limit + 5000,
    )
    for key in ["status", "page_id", "data_contract_key", "payload", "row_count", "payload_size_bytes", "latency", "selected_symbol", "mode", "date", "start", "end", "safety_contract", "empty_state", "next_refresh_hint", "row_limit"]:
        assert key in envelope
    assert envelope["row_limit"]["clamped"] is True
    assert envelope["row_limit"]["truncated"] is True
    assert envelope["row_limit"]["total_rows_before_limit"] == definition.max_row_limit + 5
    assert envelope["row_limit"]["rendered_rows"] == definition.max_row_limit


def test_latency_profiler_records_duration_payload_size_and_performance_payload():
    profiler = DashboardLatencyProfiler(max_records=25, warn_ms=0.001, red_ms=100000)
    payload, record = profiler.measure("commandcockpit", lambda: {"rows": [{"a": 1}, {"a": 2}]}, source_cache_hit=True)
    assert payload["rows"]
    row = record.to_dict()
    assert row["duration_ms"] >= 0
    assert row["payload_size_bytes"] > 0
    assert row["row_count"] == 2
    perf = profiler.performance_payload()
    assert perf["status"] == "OK"
    assert perf["recent_page_api_latency"]
    assert perf["broker_kite_call"] is False
    assert perf["decision_recompute_from_dashboard"] is False


def test_data_service_page_api_registry_and_empty_page_payload_are_safe(tmp_path):
    service = make_service(tmp_path)
    registry_payload = service.dashboard_page_api_registry_payload()
    assert registry_payload["status"] == "OK"
    assert "commandcockpit" in registry_payload["pages"]
    page = service.dashboard_page_payload("executiontruth", None, None, "PAPER", "NIFTY", limit=10)
    assert page["status"] == "OK"
    assert page["page_id"] == "executiontruth"
    assert page["broker_kite_call"] is False
    assert page["telegram_api_call"] is False
    assert page["order_api_call"] is False
    assert page["decision_recompute_from_dashboard"] is False
    assert page["runtime_start_from_dashboard"] is False
    assert page["config_apply_from_page_api"] is False
    assert page["empty_state"]["safe_state"] == "DATA_MISSING"
    assert "rows_read" in page
    assert "rows_returned" in page
    assert isinstance(page.get("source_manifest"), dict)
    assert isinstance(page.get("missing_categories"), list)
    assert isinstance(page.get("optional_missing_categories"), list)
    assert page.get("data_status")


def test_all_registered_page_api_payloads_render_with_source_manifest_and_no_side_effects(tmp_path):
    service = make_service(tmp_path)
    for page_definition in get_registered_dashboard_pages():
        page = service.dashboard_page_payload(
            page_definition.page_id,
            "2026-06-06",
            "2026-06-06",
            "PAPER",
            "NIFTY",
            limit=5,
        )
        assert page["status"] == "OK", page_definition.page_id
        assert page["page_id"] == page_definition.page_id
        assert page["data_contract_key"] == page_definition.data_contract_key
        assert isinstance(page.get("source_manifest"), dict), page_definition.page_id
        assert page["source_manifest"]["page_id"] == page_definition.page_id
        assert page["source_manifest"]["data_contract_key"] == page_definition.data_contract_key
        assert isinstance(page.get("rows_read"), int), page_definition.page_id
        assert isinstance(page.get("rows_returned"), int), page_definition.page_id
        assert isinstance(page.get("missing_categories"), list), page_definition.page_id
        assert isinstance(page.get("optional_missing_categories"), list), page_definition.page_id
        assert page.get("data_status"), page_definition.page_id
        assert (isinstance(page.get("rendered_html"), str) and page["rendered_html"]) or isinstance(page.get("render_diagnostic"), dict), page_definition.page_id
        assert "rendered_html_error" not in page, page_definition.page_id
        assert page["broker_kite_call"] is False
        assert page["telegram_api_call"] is False
        assert page["order_api_call"] is False
        assert page["decision_recompute_from_dashboard"] is False
        assert page["runtime_start_from_dashboard"] is False
        assert page["dashboard_full_payload_call"] is False


def test_unknown_page_id_returns_diagnostic_without_full_summary(tmp_path):
    service = make_service(tmp_path)
    page = service.dashboard_page_payload("unknownpage", "2026-06-05", "2026-06-05", "PAPER", "NIFTY", limit=5)
    assert page["status"] == "ERROR"
    assert page["error"] == "PAGE_NOT_REGISTERED"
    assert page["dashboard_full_payload_call"] is False
    assert page["broker_kite_call"] is False
    assert page["order_api_call"] is False
    assert page["decision_recompute_from_dashboard"] is False
    assert page["source_manifest"]["data_status"] == "PAGE_NOT_REGISTERED"


def test_dashboard_shell_does_not_load_full_dashboard_payload(tmp_path, monkeypatch):
    service = make_service(tmp_path)
    monkeypatch.setattr(service, "_load_all", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("shell must not load all categories")))
    payload = service.dashboard_shell_payload("2026-06-04", "2026-06-04", "PAPER", "NIFTY")
    assert payload["status"] == "OK"
    assert payload["dashboard_behavior"] == "LIGHTWEIGHT_ON_DEMAND_SHELL"
    assert payload["dashboard_pages"] == {}
    assert payload["dashboard_lazy_loading"]["enabled"] is True
    assert payload["dashboard_lazy_loading"]["full_summary_endpoint"] == "/api/dashboard/full-summary"
    assert payload["broker_kite_call"] is False
    assert payload["order_api_call"] is False


def test_page_payload_does_not_call_monolithic_dashboard_payload(tmp_path, monkeypatch):
    service = make_service(tmp_path)
    monkeypatch.setattr(service, "dashboard_payload", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("page API must not call full dashboard_payload")))
    page = service.dashboard_page_payload("papermarketvalidation", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=10)
    assert page["status"] == "OK"
    assert page["page_id"] == "papermarketvalidation"
    assert page["dashboard_full_payload_call"] is False
    assert page["dashboard_behavior"] == "TRUE_PAGE_LEVEL_ON_DEMAND_PAYLOAD"
    assert page["safety_contract"]["broker_kite_call"] is False


def test_page_payload_includes_source_manifest_for_page_level_debug(tmp_path):
    logs = tmp_path / "decision_summary"
    logs.mkdir(parents=True)
    (logs / "decision_summary_2026-06-04.csv").write_text(
        "timestamp,instrument,mode,status,primary_reject_reason\n"
        "2026-06-04T09:20:00,NIFTY,PAPER,NO_TRADE,TEST_GATE\n",
        encoding="utf-8",
    )
    service = make_service(tmp_path)
    page = service.dashboard_page_payload("decisiontruth", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=50)
    assert page["status"] == "OK"
    assert page["source_manifest"]["data_status"] == "DATA_AVAILABLE"
    assert page["payload"]["source_manifest"]["rows_returned"] >= 1
    assert any(src["category"] == "decision_summary" and src["rows_after_filter"] == 1 for src in page["source_manifest"]["sources"])


def test_page_health_contract_coverage_catches_registered_builder_gaps(tmp_path):
    service = make_service(tmp_path)
    health = service.dashboard_page_health_payload("2026-06-04", "2026-06-04", "PAPER", "NIFTY")
    audit = health["contract_coverage_audit"]
    assert audit["registered_page_count"] == len(get_dashboard_page_api_registry())
    assert audit["missing_category_map_count"] == 0
    assert audit["builder_gap_count"] == 0
    rows = {row["page_id"]: row for row in audit["per_page"]}
    assert rows["backtestautopsy"]["builder_status"] == "BUILDER_AVAILABLE"
    assert "source_manifest_expected_on_page_api" in audit["contract"]


def test_backtest_autopsy_page_api_uses_real_contract_not_empty_fallback(tmp_path):
    service = make_service(tmp_path)
    page = service.dashboard_page_payload("backtestautopsy", "2026-06-04", "2026-06-04", "PAPER", "NIFTY", limit=50)
    assert page["status"] == "OK"
    assert page["data_contract_key"] == "backtest_trade_autopsy"
    assert "summary" in page["payload"]
    assert "loss_attribution" in page["payload"]
    assert page["payload"]["data_contract"][0]["historical_fetch_from_dashboard"] == "NO"
    assert "rendered_html" in page


def test_dashboard_performance_payload_after_page_api_call(tmp_path):
    service = make_service(tmp_path)
    service.dashboard_page_payload("commandcockpit", None, None, "PAPER", "NIFTY", limit=20)
    perf = service.dashboard_performance_payload()
    assert perf["status"] == "OK"
    assert perf["recent_page_api_latency"]
    assert perf["page_summary"]
    assert perf["payload_size_summary"]["total_payload_size_bytes"] >= 0
    assert perf["row_count_summary"]["total_rows_returned"] >= 0


def test_existing_page_specific_endpoints_service_methods_still_work(tmp_path):
    service = make_service(tmp_path)
    assert isinstance(service.dashboard_payload(None, None, "PAPER", "NIFTY"), dict)
    assert service.unified_cockpit_payload(None, None, "PAPER", "NIFTY")["status"] == "OK"
    assert service.execution_truth_payload(None, None, "PAPER", "NIFTY")["status"] == "OK"
    assert service.position_risk_payload(None, None, "PAPER", "NIFTY")["status"] == "OK"


def test_lazy_loading_metadata_is_embedded_without_rewriting_dashboard_frontend():
    metadata = lazy_loading_metadata()
    assert "commandcockpit" in metadata
    assert metadata["commandcockpit"]["api_path"] == "/api/dashboard/page/commandcockpit"
    assert "phase15PageApiMetadata" in DASHBOARD_HTML
    assert "OPTIONEDGE_PAGE_API_REGISTRY" in DASHBOARD_HTML
    assert "{PAGE_API_METADATA}" not in DASHBOARD_HTML
    assert "oeLoadLegacyDashboardData" in DASHBOARD_HTML
    assert "PAGE_API_NOT_BOUND" in DASHBOARD_HTML
    assert "p.set('page_id',pageId)" in DASHBOARD_HTML
    assert "fetchJson('/api/dashboard/full-summary" not in DASHBOARD_HTML
    assert "FULL_SUMMARY_FALLBACK" not in DASHBOARD_HTML


def test_phase14_to_phase4_pages_still_render_and_old_pages_exist():
    for page_id in ["positionrisk", "executiontruth", "commandcockpit", "configgovernance", "runtimecontrol", "decisiontruth"]:
        assert get_page_definition(page_id) is not None
        html = render_dashboard_page(page_id, {})
        assert "page-" in html or "Safety Contract" in html
    assert get_page_definition("positioncontrol") is not None


def test_launch_json_preserved():
    launch = Path(".vscode/launch.json")
    assert launch.exists()
    text = launch.read_text(encoding="utf-8")
    assert "OptionEdge_AI - Continuous Paper" in text
    assert "justMyCode" in text
