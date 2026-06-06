from __future__ import annotations

from pathlib import Path

from optionedge_ai.realtime_dashboard.auth.rbac import DashboardRole
from optionedge_ai.realtime_dashboard.auth.runtime_binding import (
    ControlledRuntimeAdapter,
    RuntimeBindingConfig,
    RuntimeBindingStore,
    RuntimeStartupPolicy,
    build_runtime_startup_request,
)
from optionedge_ai.realtime_dashboard.auth.runtime_control import (
    SHUTDOWN_STAGE_ORDER,
    RuntimeLifecycleStatusModel,
    lifecycle_from_binding,
    role_can_stop_runtime,
    role_can_view_runtime_control,
    runtime_control_payload,
    shutdown_stage_rows,
)
from optionedge_ai.realtime_dashboard.page_registry import (
    filter_pages_for_role,
    get_page_definition,
    render_dashboard_page,
)
from optionedge_ai.realtime_dashboard.page_renderers.runtime_control_page import render_runtime_control_page


def _adapter(tmp_path: Path) -> ControlledRuntimeAdapter:
    config = RuntimeBindingConfig(
        enabled=True,
        start_after_login=True,
        allowed_modes=("PAPER", "LIVE"),
        default_mode="PAPER",
        selected_symbols=("NIFTY", "BANKNIFTY"),
        allow_live_start=False,
        require_admin_for_live=True,
        force_paper_for_trader=True,
        policy=RuntimeStartupPolicy.PAPER_ONLY,
        binding_store_path=str(tmp_path / "runtime_bindings.json"),
    )
    return ControlledRuntimeAdapter(config, RuntimeBindingStore(config.binding_store_path))


def _start_paper(adapter: ControlledRuntimeAdapter, *, role: str = "TRADER", username: str = "trader"):
    req = build_runtime_startup_request(
        session_id="ses_test",
        auth_session_id="auth_test",
        user_id="u1",
        username=username,
        role=role,
        broker="Zerodha",
        trading_mode="PAPER",
        selected_symbols=["NIFTY", "BANKNIFTY"],
        config_updated=True,
        runtime_policy=RuntimeStartupPolicy.PAPER_ONLY,
    )
    result = adapter.start_runtime(req, config_valid=True)
    assert result.allowed is True
    return result


def test_runtime_control_page_registered_and_role_aware():
    page = get_page_definition("runtimecontrol")
    assert page is not None
    assert page.page_id == "runtimecontrol"
    assert page.nav_group == "System & Diagnostics"
    assert "ADMIN" in page.required_roles
    assert "TRADER" in page.required_roles
    assert "DEVELOPER_SUPPORT" in page.required_roles
    admin_pages = [p.page_id for p in filter_pages_for_role(DashboardRole.ADMIN, session_available=True)]
    trader_pages = [p.page_id for p in filter_pages_for_role(DashboardRole.TRADER, session_available=True)]
    viewer_pages = [p.page_id for p in filter_pages_for_role(DashboardRole.VIEWER, session_available=True)]
    support_pages = [p.page_id for p in filter_pages_for_role(DashboardRole.DEVELOPER_SUPPORT, session_available=True)]
    assert "runtimecontrol" in admin_pages
    assert "runtimecontrol" in trader_pages
    assert "runtimecontrol" not in viewer_pages
    assert "runtimecontrol" in support_pages


def test_runtime_control_page_renders_empty_state():
    html = render_dashboard_page("runtimecontrol")
    assert "Runtime Control Panel" in html
    assert "runtimeEmptyState" in html
    assert "No Runtime Bound" in html
    assert "No raw main.py launch" in html
    assert "No broker/Kite/Telegram call" in html


def test_runtime_control_page_shows_bound_runtime_status(tmp_path: Path):
    adapter = _adapter(tmp_path)
    result = _start_paper(adapter)
    payload = runtime_control_payload(
        adapter=adapter,
        auth_session_id="auth_test",
        requester_role="TRADER",
        requester_username="trader",
        auth_session_valid=True,
        developer_flow_preserved=False,
    )
    html = render_runtime_control_page(payload.to_dict())
    assert result.runtime_session_id in html
    assert "RUNNING" in html
    assert "NIFTY" in html
    assert "BANKNIFTY" in html
    assert "raw_main_py_launched" in html


def test_runtime_lifecycle_model_includes_required_fields(tmp_path: Path):
    adapter = _adapter(tmp_path)
    _start_paper(adapter)
    record = adapter.binding_store.get_by_auth_session("auth_test")
    model = lifecycle_from_binding(record, config=adapter.config, auth_session_valid=True, developer_flow_preserved=False)
    data = model.to_dict()
    required = {
        "runtime_session_id",
        "auth_session_id",
        "username",
        "role",
        "status",
        "trading_mode",
        "selected_symbols",
        "started_at",
        "stopped_at",
        "stop_reason",
        "cleanup_status",
        "graceful_stop_requested",
        "force_stop_required",
        "background_workers_status",
        "websocket_status",
        "log_flush_status",
        "audit_status",
        "safety_message",
    }
    assert required.issubset(data.keys())
    assert data["status"] == "RUNNING"
    assert data["broker_order_call"] is False
    assert data["raw_main_py_launched"] is False
    assert data["telegram_api_call"] is False


def test_graceful_shutdown_stages_render_in_order():
    rows = shutdown_stage_rows("RUNNING", stop_requested=True)
    assert [r["stage"] for r in rows] == [s.value for s in SHUTDOWN_STAGE_ORDER]
    stopped = shutdown_stage_rows("STOPPED", stop_requested=True)
    assert stopped[0]["state"] == "DONE"
    assert any(r["stage"] == "STOPPED" and r["state"] == "DONE" for r in stopped)


def test_role_behavior_for_stop_permissions():
    assert role_can_view_runtime_control("ADMIN") is True
    assert role_can_view_runtime_control("TRADER") is True
    assert role_can_view_runtime_control("DEVELOPER_SUPPORT") is True
    assert role_can_view_runtime_control("VIEWER") is False
    assert role_can_stop_runtime("ADMIN", owner_username="t1", requester_username="admin") is True
    assert role_can_stop_runtime("TRADER", owner_username="t1", requester_username="t1") is True
    assert role_can_stop_runtime("TRADER", owner_username="t1", requester_username="t2") is False
    assert role_can_stop_runtime("VIEWER", owner_username="t1", requester_username="t1") is False
    assert role_can_stop_runtime("DEVELOPER_SUPPORT", owner_username="t1", requester_username="t1") is False


def test_runtime_control_payload_no_broker_telegram_or_order_calls(tmp_path: Path):
    adapter = _adapter(tmp_path)
    _start_paper(adapter)
    payload = runtime_control_payload(
        adapter=adapter,
        auth_session_id="auth_test",
        requester_role="TRADER",
        requester_username="trader",
        auth_session_valid=True,
        developer_flow_preserved=False,
    )
    data = payload.to_dict()
    assert data["safety_contract"]["broker_order_call"] is False
    assert data["safety_contract"]["kite_call"] is False
    assert data["safety_contract"]["telegram_api_call"] is False
    assert data["safety_contract"]["raw_main_py_launched"] is False
    assert data["safety_contract"]["decision_recompute_from_dashboard"] is False


def test_runtime_stop_updates_lifecycle(tmp_path: Path):
    adapter = _adapter(tmp_path)
    started = _start_paper(adapter)
    stopped = adapter.stop_runtime("auth_test", graceful=True, stop_reason="TEST_STOP")
    assert stopped.allowed is True
    assert stopped.runtime_status == "STOPPED"
    payload = runtime_control_payload(
        adapter=adapter,
        auth_session_id="auth_test",
        requester_role="TRADER",
        requester_username="trader",
        auth_session_valid=True,
        developer_flow_preserved=False,
    )
    assert payload.runtime.status == "STOPPED"
    assert payload.runtime.cleanup_status == "GRACEFUL_STOPPED"
    assert payload.runtime.stop_reason == "TEST_STOP"
    assert payload.runtime.runtime_session_id == started.runtime_session_id


def test_runtime_binding_disabled_preserves_developer_flow(tmp_path: Path):
    config = RuntimeBindingConfig(enabled=False, binding_store_path=str(tmp_path / "rt.json"))
    adapter = ControlledRuntimeAdapter(config, RuntimeBindingStore(config.binding_store_path))
    payload = runtime_control_payload(
        adapter=adapter,
        auth_session_id="",
        requester_role="DEVELOPER_SUPPORT",
        requester_username="developer",
        auth_session_valid=False,
        developer_flow_preserved=True,
    )
    assert payload.runtime.status == "NOT_BOUND"
    assert payload.runtime.developer_flow_preserved is True
    assert "RUNTIME_BINDING_DISABLED" in payload.warnings


def test_developer_support_cannot_start_trading_runtime(tmp_path: Path):
    adapter = _adapter(tmp_path)
    req = build_runtime_startup_request(
        session_id="ses_support",
        auth_session_id="auth_support",
        user_id="support",
        username="support",
        role="DEVELOPER_SUPPORT",
        broker="Zerodha",
        trading_mode="PAPER",
        selected_symbols=["NIFTY"],
        config_updated=True,
        runtime_policy=RuntimeStartupPolicy.PAPER_ONLY,
    )
    result = adapter.start_runtime(req, config_valid=True)
    assert result.allowed is False
    assert result.reason == "DEVELOPER_SUPPORT_RUNTIME_START_DENIED_BY_DEFAULT"


def test_raw_main_not_imported_or_launched_by_runtime_control_sources():
    checked_files = [
        Path("optionedge_ai/realtime_dashboard/auth/runtime_control.py"),
        Path("optionedge_ai/realtime_dashboard/page_renderers/runtime_control_page.py"),
        Path("optionedge_ai/realtime_dashboard/auth/runtime_binding.py"),
    ]
    for file in checked_files:
        text = file.read_text(encoding="utf-8")
        assert "import optionedge_ai.main" not in text
        assert "from optionedge_ai.main" not in text
        assert "subprocess" not in text
        assert "KiteConnect" not in text
        assert "from optionedge_ai.orchestration.decision_pipeline" not in text
        assert "import optionedge_ai.orchestration.decision_pipeline" not in text
