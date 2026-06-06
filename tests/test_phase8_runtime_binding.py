from __future__ import annotations

import json
from pathlib import Path

from optionedge_ai.realtime_dashboard.auth import (
    ControlledRuntimeAdapter,
    DashboardAuthConfig,
    LocalAuthSessionStore,
    RuntimeBindingConfig,
    RuntimeBindingStore,
    RuntimeStartupPolicy,
    SessionAuditLogger,
    SessionRuntimeManager,
    build_runtime_startup_request,
    dashboard_auth_access_state,
    render_login_page,
)
from optionedge_ai.realtime_dashboard.auth.runtime_binding import runtime_binding_config_from_settings
from optionedge_ai.realtime_dashboard.page_registry import filter_pages_for_role, render_dashboard_page
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML



class DummySettings:
    def __init__(self, values: dict[str, object]):
        self.values = values

    def get(self, key: str, default=None):
        return self.values.get(key, default)


def _request(role: str = "TRADER", mode: str = "PAPER", auth_session_id: str = "auth_1"):
    return build_runtime_startup_request(
        session_id="ses_1",
        auth_session_id=auth_session_id,
        user_id="u1",
        username="nirmal",
        role=role,
        broker="Zerodha",
        trading_mode=mode,
        selected_symbols=["NIFTY", "BANKNIFTY"],
        config_updated=True,
        requested_by_ip="127.0.0.1",
        user_agent="pytest",
        runtime_policy=RuntimeStartupPolicy.PAPER_ONLY,
    )


def test_phase8_runtime_binding_disabled_preserves_old_developer_flow(tmp_path: Path) -> None:
    cfg = RuntimeBindingConfig(enabled=False, start_after_login=False, binding_store_path=str(tmp_path / "bindings.json"))
    adapter = ControlledRuntimeAdapter(cfg)
    result = adapter.validate_start_request(_request(), config_valid=True)
    assert result.allowed is False
    assert result.reason == "RUNTIME_BINDING_DISABLED"
    assert result.developer_flow_preserved is True

    auth_state = dashboard_auth_access_state(DashboardAuthConfig(enabled=False, require_auth_for_dashboard=True), has_valid_session=False)
    assert auth_state["dashboard_allowed"] is True
    assert auth_state["developer_flow_preserved"] is True


def test_phase8_role_and_mode_policy_gates(tmp_path: Path) -> None:
    cfg = RuntimeBindingConfig(
        enabled=True,
        start_after_login=True,
        allowed_modes=("PAPER", "LIVE"),
        allow_live_start=False,
        policy=RuntimeStartupPolicy.PAPER_ONLY,
        binding_store_path=str(tmp_path / "bindings.json"),
    )
    adapter = ControlledRuntimeAdapter(cfg)

    assert adapter.validate_start_request(_request("VIEWER", "PAPER"), config_valid=True).reason == "VIEWER_ROLE_CANNOT_START_RUNTIME"
    assert adapter.validate_start_request(_request("DEVELOPER_SUPPORT", "PAPER"), config_valid=True).reason == "DEVELOPER_SUPPORT_RUNTIME_START_DENIED_BY_DEFAULT"
    assert adapter.validate_start_request(_request("TRADER", "PAPER"), config_valid=True).allowed is True
    assert adapter.validate_start_request(_request("TRADER", "LIVE"), config_valid=True).reason == "TRADER_LIVE_START_FORCED_TO_PAPER"
    assert adapter.validate_start_request(_request("ADMIN", "LIVE"), config_valid=True).reason == "LIVE_RUNTIME_START_DISABLED"

    live_cfg = RuntimeBindingConfig(
        enabled=True,
        start_after_login=True,
        allowed_modes=("PAPER", "LIVE"),
        allow_live_start=True,
        require_admin_for_live=True,
        policy=RuntimeStartupPolicy.RESTRICTED_LIVE_REQUIRES_ADMIN,
        binding_store_path=str(tmp_path / "live_bindings.json"),
    )
    live_adapter = ControlledRuntimeAdapter(live_cfg)
    live_req = build_runtime_startup_request(
        session_id="ses_2",
        auth_session_id="auth_live",
        user_id="u_admin",
        username="admin",
        role="ADMIN",
        broker="Zerodha",
        trading_mode="LIVE",
        selected_symbols=["NIFTY"],
        config_updated=True,
        runtime_policy=RuntimeStartupPolicy.RESTRICTED_LIVE_REQUIRES_ADMIN,
    )
    assert live_adapter.validate_start_request(live_req, config_valid=True).allowed is True


def test_phase8_missing_config_denies_runtime_start_safely(tmp_path: Path) -> None:
    cfg = RuntimeBindingConfig(enabled=True, start_after_login=True, policy=RuntimeStartupPolicy.PAPER_ONLY, binding_store_path=str(tmp_path / "bindings.json"))
    adapter = ControlledRuntimeAdapter(cfg)
    result = adapter.validate_start_request(_request("TRADER", "PAPER"), config_valid=False)
    assert result.allowed is False
    assert result.reason == "MISSING_OR_INVALID_RUNTIME_CONFIG"


def test_phase8_start_runtime_binds_session_without_launching_raw_entrypoint(tmp_path: Path) -> None:
    cfg = RuntimeBindingConfig(enabled=True, start_after_login=True, policy=RuntimeStartupPolicy.PAPER_ONLY, binding_store_path=str(tmp_path / "bindings.json"))
    adapter = ControlledRuntimeAdapter(cfg)
    req = _request("TRADER", "PAPER")
    result = adapter.start_runtime(req, config_valid=True)
    assert result.allowed is True
    assert result.runtime_status == "RUNNING"
    status = adapter.runtime_status(req.auth_session_id)
    assert status["runtime_bound"] is True
    assert status["trading_mode"] == "PAPER"
    assert status["selected_symbols"] == ["NIFTY", "BANKNIFTY"]
    raw = (tmp_path / "bindings.json").read_text(encoding="utf-8")
    assert "access_token" not in raw.lower()
    assert "telegram" not in raw.lower()

    source = Path("optionedge_ai/realtime_dashboard/auth/runtime_binding.py").read_text(encoding="utf-8")
    forbidden = ("from optionedge_ai.main", "import optionedge_ai.main", "subprocess", "os.system", "place_order", "KiteConnect", "KiteTicker")
    for token in forbidden:
        assert token not in source


def test_phase8_login_flow_can_create_auth_session_and_runtime_binding_when_allowed(tmp_path: Path) -> None:
    audit = SessionAuditLogger(tmp_path / "sessions.jsonl")
    runtime_mgr = SessionRuntimeManager(audit_logger=audit)
    session = runtime_mgr.create_session("u1", "nirmal", "TRADER", start_market_scan=False)
    auth_store = LocalAuthSessionStore(tmp_path / "auth_sessions.json")
    token, auth_record = auth_store.create_session_token(user_id="u1", username="nirmal", role="TRADER", runtime_session_id=session.session_id)
    assert auth_store.validate_session_token(token) is not None

    cfg = RuntimeBindingConfig(enabled=True, start_after_login=True, policy=RuntimeStartupPolicy.PAPER_ONLY, binding_store_path=str(tmp_path / "bindings.json"))
    adapter = ControlledRuntimeAdapter(cfg)
    req = build_runtime_startup_request(
        session_id=session.session_id,
        auth_session_id=auth_record.auth_session_id,
        user_id="u1",
        username="nirmal",
        role="TRADER",
        broker="Zerodha",
        trading_mode="PAPER",
        selected_symbols=["NIFTY"],
        config_updated=True,
        runtime_policy=cfg.policy,
    )
    result = adapter.start_runtime(req, config_valid=True)
    assert result.status == "STARTED"
    bound = adapter.runtime_status(auth_record.auth_session_id)
    assert bound["runtime_bound"] is True
    assert bound["username"] == "nirmal"


def test_phase8_runtime_status_and_stop_payload_model(tmp_path: Path) -> None:
    cfg = RuntimeBindingConfig(enabled=True, start_after_login=True, policy=RuntimeStartupPolicy.PAPER_ONLY, binding_store_path=str(tmp_path / "bindings.json"))
    adapter = ControlledRuntimeAdapter(cfg)
    req = _request("TRADER", "PAPER", auth_session_id="auth_stop")
    adapter.start_runtime(req, config_valid=True)
    status = adapter.runtime_status("auth_stop")
    assert status["runtime_bound"] is True
    assert status["runtime_status"] == "RUNNING"
    stopped = adapter.stop_runtime("auth_stop", graceful=True, force_after_timeout=True, stop_reason="TEST_STOP")
    assert stopped.status == "STOPPED"
    status2 = adapter.runtime_status("auth_stop")
    assert status2["runtime_status"] == "STOPPED"
    assert status2["cleanup_status"] == "GRACEFUL_STOPPED"
    assert status2["stop_reason"] == "TEST_STOP"


def test_phase8_logout_stops_bound_runtime_when_stop_on_logout_true(tmp_path: Path) -> None:
    calls: list[str] = []
    audit = SessionAuditLogger(tmp_path / "sessions.jsonl")
    runtime_mgr = SessionRuntimeManager(audit_logger=audit, graceful_stop_callbacks=[lambda s: calls.append("graceful") or "STOPPED"])
    session = runtime_mgr.create_session("u1", "nirmal", "TRADER", start_market_scan=False)
    cfg = RuntimeBindingConfig(enabled=True, start_after_login=True, stop_on_logout=True, policy=RuntimeStartupPolicy.PAPER_ONLY, binding_store_path=str(tmp_path / "bindings.json"))
    adapter = ControlledRuntimeAdapter(cfg)
    adapter.start_runtime(_request("TRADER", "PAPER", auth_session_id="auth_logout"), config_valid=True)
    stop = adapter.stop_runtime("auth_logout", graceful=True, force_after_timeout=True, stop_reason="LOGOUT")
    closed = runtime_mgr.logout(session.session_id, logout_type="MANUAL")
    assert stop.status == "STOPPED"
    assert closed is not None
    assert calls == ["graceful"]


def test_phase8_runtime_binding_config_from_settings_yaml_compatible() -> None:
    settings = DummySettings({
        "runtime_binding.enabled": True,
        "runtime_binding.start_after_login": True,
        "runtime_binding.allowed_modes": ["PAPER", "LIVE"],
        "runtime_binding.default_mode": "PAPER",
        "runtime_binding.selected_symbols": ["NIFTY"],
        "runtime_binding.allow_live_start": True,
        "runtime_binding.require_admin_for_live": True,
        "runtime_binding.force_paper_for_trader": True,
        "runtime_binding.stop_on_logout": True,
        "runtime_binding.graceful_stop_timeout_seconds": 7,
        "runtime_binding.policy": "restricted_live_requires_admin",
        "runtime_binding.binding_store_path": "data/auth/custom_bindings.json",
    })
    cfg = runtime_binding_config_from_settings(settings)
    assert cfg.enabled is True
    assert cfg.allowed_modes == ("PAPER", "LIVE")
    assert cfg.selected_symbols == ("NIFTY",)
    assert cfg.policy == RuntimeStartupPolicy.RESTRICTED_LIVE_REQUIRES_ADMIN
    assert cfg.graceful_stop_timeout_seconds == 7


def test_phase8_phase7_phase6_phase5_phase4_compatibility() -> None:
    assert render_login_page(first_admin_bootstrap=True).count("OptionEdge_AI") >= 1
    assert "decisiontruth" in {page.page_id for page in filter_pages_for_role("DEVELOPER_SUPPORT", session_available=True)}
    decision = render_dashboard_page("decisiontruth")
    assert "Decision Truth Journey" in decision
    assert "Index-proxy estimate only" in decision
    assert 'id="page-userrights"' in DASHBOARD_HTML


def test_phase8_no_broker_kite_order_flow_in_runtime_binding_modules() -> None:
    paths = [
        Path("optionedge_ai/realtime_dashboard/auth/runtime_binding.py"),
        Path("optionedge_ai/realtime_dashboard/auth/auth_config.py"),
        Path("optionedge_ai/realtime_dashboard/auth/local_auth_session_store.py"),
    ]
    text = "\n".join(path.read_text(encoding="utf-8") for path in paths)
    forbidden = ("KiteConnect", "KiteTicker", "place_order", "regular_order", "DecisionPipeline", "LiveSnapshotProvider", "subprocess.Popen")
    for token in forbidden:
        assert token not in text


def test_phase8_launch_json_preserves_existing_profiles_without_admin_config_dependency() -> None:
    text = Path(".vscode/launch.json").read_text(encoding="utf-8")
    assert "OptionEdge_AI - Continuous Paper + Browser Dashboard" in text
    assert "OptionEdge_AI - Refresh Zerodha Instruments" in text
    assert "OptionEdge_AI - ADMIN Direct Dashboard + Auto PAPER Scan" in text
    assert "app_config_admin_dashboard.yaml" not in text
