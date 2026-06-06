from __future__ import annotations

import csv
import io
import json
import os
import threading
import socket
from datetime import datetime, timezone
from types import SimpleNamespace
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from optionedge_ai.config.settings import Settings
from optionedge_ai.validation_dashboard import ValidationDashboardRunner
from .data_service import RealtimeDashboardDataService
from .html_page import DASHBOARD_HTML, render_dashboard_html
from optionedge_ai.external_context import ExternalContextAutoUpdater
from optionedge_ai.realtime_dashboard.auth import (
    RegistrationRequest,
    DashboardAuthConfig,
    LocalAuthSessionStore,
    LoginAttemptGuard,
    SafeYamlConfigUpdater,
    SessionAuditLogger,
    SessionRuntimeManager,
    UserStore,
    build_auth_cookie_header,
    build_clear_auth_cookie_header,
    ControlledRuntimeAdapter,
    RuntimeBindingStore,
    RuntimeBindingRecord,
    LocalSecretsVault,
    credential_vault_config_from_settings,
    credential_audit_rows,
    build_runtime_startup_request,
    runtime_binding_config_from_settings,
    dashboard_auth_config_from_settings,
    mask_secret,
    read_cookie_value,
    render_login_page,
    render_user_rights_page,
    build_dashboard_session_identity,
    runtime_control_payload,
    role_can_stop_runtime,
    ConfigApprovalWorkflow,
    ConfigChangeRequestStore,
    config_governance_config_from_settings,
    config_governance_payload,
)
from optionedge_ai.realtime_dashboard.runtime_profile import build_dashboard_runtime_profile
from optionedge_ai.realtime_dashboard.auth.rbac import has_permission, missing_permission, normalize_role


class ExclusiveDashboardHTTPServer(ThreadingHTTPServer):
    """Threaded localhost server with exclusive Windows port ownership.

    Python's stdlib HTTPServer enables address reuse. On Windows that can allow
    stale dashboard processes to keep accepting requests on the same localhost
    port, which makes browser pages randomly hit an old/stuck API process. The
    dashboard is an operator console, so one port must have exactly one owner.
    """

    # On Windows, ThreadingHTTPServer/HTTPServer defaults to SO_REUSEADDR=1,
    # which can allow a new dashboard process to bind beside a stale owner.
    # On POSIX, SO_REUSEADDR is needed for clean restarts after TIME_WAIT.
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self) -> None:
        self.exclusive_bind_enabled = False
        self.exclusive_bind_error = ""
        if os.name == "nt":
            exclusive = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
            if exclusive is not None:
                try:
                    self.socket.setsockopt(socket.SOL_SOCKET, exclusive, 1)
                    self.exclusive_bind_enabled = True
                except OSError as exc:
                    # Do not make the dashboard unusable if Winsock rejects the
                    # option on a local runtime. With allow_reuse_address=False,
                    # bind still fails when the port is genuinely owned.
                    self.exclusive_bind_error = str(exc)
        super().server_bind()


class RealtimeDashboardServer:
    """Standard-library browser dashboard server.

    It can run in a separate VS Code debug target while the trading engine runs
    in another debug target, or it can be started separately on the same machine.
    No external web framework is required.
    """

    def __init__(self, settings: Settings, host: str = "127.0.0.1", port: int = 8765, auto_open: bool = True, dashboard_auth_mode: str | None = None, dashboard_landing_page: str | None = None, runtime_mode: str | None = None, auto_start_scan: bool = False):
        self.settings = settings
        self.host = host
        self.port = int(port)
        self.auto_open = auto_open
        self.runtime_profile = build_dashboard_runtime_profile(
            settings,
            dashboard_auth_mode=dashboard_auth_mode,
            dashboard_landing_page=dashboard_landing_page,
            runtime_mode=runtime_mode,
            auto_start_scan=auto_start_scan,
        )
        self.context_updater = ExternalContextAutoUpdater(settings)
        self.service = RealtimeDashboardDataService(
            db_url=settings.get("storage.db.url", "sqlite:///data/optionedge_ai.db"),
            csv_base_path=settings.get("storage.csv.base_path", "data/logs"),
            dashboard_config=settings.get("dashboard_server", {}),
            context_updater=self.context_updater,
            settings=settings,
        )

    def _make_server(self) -> ThreadingHTTPServer:
        return ExclusiveDashboardHTTPServer((self.host, self.port), self._handler_factory())

    def serve_forever(self) -> None:
        httpd = self._make_server()
        url = f"http://{self.host}:{self.port}"
        print(json.dumps({"status": "DASHBOARD_SERVER_STARTED", "url": url, "auto_open": self.auto_open, "runtime_profile": self.runtime_profile.to_public_dict()}, indent=2))
        if self.auto_open:
            threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print(json.dumps({"status": "DASHBOARD_SERVER_STOPPED", "reason": "KeyboardInterrupt"}, indent=2))
        finally:
            httpd.server_close()

    def start_background(self) -> ThreadingHTTPServer:
        """Start dashboard in a daemon thread and return the HTTP server handle."""
        httpd = self._make_server()
        url = f"http://{self.host}:{self.port}"
        thread = threading.Thread(target=httpd.serve_forever, name="OptionEdgeDashboardServer", daemon=True)
        thread.start()
        print(json.dumps({"status": "DASHBOARD_SERVER_STARTED_BACKGROUND", "url": url, "auto_open": self.auto_open, "runtime_profile": self.runtime_profile.to_public_dict()}, indent=2))
        if self.auto_open:
            threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        return httpd

    def _handler_factory(self):
        service = self.service
        settings = self.settings
        runtime_profile = self.runtime_profile
        user_store = UserStore(settings.get("dashboard_auth.user_store_path", "data/auth/users.json"))
        session_audit = SessionAuditLogger(settings.get("dashboard_auth.session_audit_path", "data/logs/dashboard_sessions.jsonl"))
        runtime_manager = SessionRuntimeManager(audit_logger=session_audit)
        config_audit_path = settings.get("dashboard_auth.config_audit_path", "data/logs/dashboard_config_updates.jsonl")
        auth_config = dashboard_auth_config_from_settings(settings)
        auth_session_store = LocalAuthSessionStore(auth_config.auth_session_store_path)
        login_attempt_guard = LoginAttemptGuard(auth_config.login_attempt_store_path, audit_logger=session_audit)
        runtime_binding_config = runtime_binding_config_from_settings(settings)
        runtime_binding_store = RuntimeBindingStore(runtime_binding_config.binding_store_path)
        runtime_adapter = ControlledRuntimeAdapter(runtime_binding_config, runtime_binding_store)
        credential_vault_config = credential_vault_config_from_settings(settings)
        credential_vault = LocalSecretsVault(
            credential_vault_config.path,
            credential_vault_config.audit_log_path,
            mask_visible_prefix=credential_vault_config.mask_visible_prefix,
            mask_visible_suffix=credential_vault_config.mask_visible_suffix,
        )
        config_governance_config = config_governance_config_from_settings(settings)
        config_change_store = ConfigChangeRequestStore(config_governance_config.change_request_store_path)
        config_workflow = ConfigApprovalWorkflow(config_governance_config, config_change_store)

        admin_runtime_session = None
        admin_auth_record = None
        if runtime_profile.auth_mode == "admin-direct":
            admin_runtime_session = runtime_manager.create_session(
                user_id="admin_direct",
                username="Admin",
                role="ADMIN",
                broker_selected="Zerodha",
                mode_selected=runtime_profile.runtime_mode,
                config_updated=False,
                start_market_scan=False,
            )
            admin_auth_record = SimpleNamespace(
                auth_session_id="admin_direct_cli",
                runtime_session_id=admin_runtime_session.session_id,
                user_id="admin_direct",
                username="Admin",
                role="ADMIN",
            )
            if runtime_profile.auto_start_allowed:
                runtime_adapter.bind_to_session(
                    admin_auth_record.auth_session_id,
                    RuntimeBindingRecord(
                        auth_session_id=admin_auth_record.auth_session_id,
                        runtime_session_id=admin_runtime_session.session_id,
                        username="Admin",
                        role="ADMIN",
                        runtime_status="AUTO_PAPER_REQUESTED",
                        started_at=datetime.now(timezone.utc).isoformat(),
                        runtime_policy="admin_direct_paper_only",
                        selected_symbols=list(runtime_binding_config.selected_symbols),
                        trading_mode="PAPER",
                        config_updated=False,
                        notes=["VS_CODE_PROFILE_OR_CLI", "CONTROL_NOT_WIRED_NO_RAW_MAIN_PY", "NO_BROKER_ORDER_CALL"],
                    ),
                )
                session_audit.write("ADMIN_DIRECT_AUTO_PAPER_SCAN_REQUESTED", admin_runtime_session, extra={"auth_session_id": admin_auth_record.auth_session_id, "runtime_profile": runtime_profile.to_public_dict()})
            elif runtime_profile.auto_start_blocked_reason:
                session_audit.write(runtime_profile.auto_start_blocked_reason, admin_runtime_session, extra={"auth_session_id": admin_auth_record.auth_session_id, "runtime_profile": runtime_profile.to_public_dict()})

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802 - stdlib API name
                parsed = urlparse(self.path)
                try:
                    if self._dashboard_get_requires_auth(parsed.path) and not self._current_auth_record():
                        self._login_required_response(parsed.path)
                        return
                    record_for_permission = self._current_auth_record()
                    record = record_for_permission
                    role = record.role if record else "ADMIN"
                    permission_for_path = self._permission_for_path(parsed.path)
                    if parsed.path.startswith("/api/") and permission_for_path not in {"dashboard.view"} and not self._require_permission(record_for_permission, permission_for_path):
                        return
                    if parsed.path in {"/", "/dashboard"}:
                        if runtime_profile.auth_mode == "login" and not self._current_auth_record():
                            self._login_required_response(parsed.path)
                        elif auth_config.enabled and auth_config.require_auth_for_dashboard and not self._current_auth_record():
                            self._login_required_response(parsed.path)
                        else:
                            self._html(render_dashboard_html(runtime_profile.to_public_dict()))
                    elif parsed.path == "/login":
                        self._html(render_login_page(first_admin_bootstrap=user_store.needs_first_admin_bootstrap(), credential_vault_enabled=credential_vault_config.enabled))
                    elif parsed.path == "/admin/users":
                        record = self._current_auth_record()
                        if auth_config.enabled and auth_config.require_auth_for_dashboard and not record:
                            self._login_required_response(parsed.path)
                            return
                        role = record.role if record else "VIEWER"
                        allowed = self._require_permission(record, "admin.users.view", browser=True)
                        if not allowed:
                            return
                        status = 200
                        self._html(
                            render_user_rights_page(
                                user_store.list_users(),
                                current_role=role,
                                session_audit_path=settings.get("dashboard_auth.session_audit_path", "data/logs/dashboard_sessions.jsonl"),
                                config_audit_path=config_audit_path,
                                credential_audit_path=credential_vault_config.audit_log_path,
                            ),
                            status=status,
                        )
                    elif parsed.path == "/api/auth/bootstrap-status":
                        self._json({"status": "OK", "first_admin_bootstrap": user_store.needs_first_admin_bootstrap()})
                    elif parsed.path == "/api/auth/roles":
                        from optionedge_ai.realtime_dashboard.auth.rbac import role_capability_rows
                        self._json({"status": "OK", "roles": role_capability_rows()})
                    elif parsed.path == "/api/auth/session":
                        record = self._current_auth_record()
                        if not record:
                            self._json({"status": "LOGIN_REQUIRED", "auth_required": True}, status=401)
                            return
                        self._json({"status": "OK", **self._session_identity(record).to_dict()})
                    elif parsed.path == "/api/auth/role-context":
                        from optionedge_ai.realtime_dashboard.page_registry import role_context
                        q = self._query(parsed)
                        record = self._current_auth_record()
                        if record:
                            self._json({"status": "OK", **role_context(record.role, session_available=True), "username": record.username, "auth_session_id": record.auth_session_id})
                        else:
                            session_available = q.get("session_available", "false").lower() in {"1", "true", "yes"}
                            if session_available:
                                self._json({"status": "LOGIN_REQUIRED", **role_context(q.get("role"), session_available=False)})
                            else:
                                self._json({"status": "OK", **role_context(q.get("role"), session_available=False)})
                    elif parsed.path == "/api/auth/navigation":
                        from optionedge_ai.realtime_dashboard.page_registry import filter_pages_for_role
                        q = self._query(parsed)
                        record = self._current_auth_record()
                        if record:
                            pages = filter_pages_for_role(record.role, session_available=True)
                            self._json({"status": "OK", "developer_flow_preserved": False, "role": record.role, "pages": [p.page_id for p in pages]})
                        else:
                            session_available = q.get("session_available", "false").lower() in {"1", "true", "yes"}
                            pages = filter_pages_for_role(q.get("role"), session_available=session_available)
                            self._json({"status": "OK", "developer_flow_preserved": not session_available, "pages": [p.page_id for p in pages]})
                    elif parsed.path == "/api/auth/session-audit":
                        from optionedge_ai.realtime_dashboard.auth.audit_viewer import session_audit_rows
                        self._json({"status": "OK", "rows": session_audit_rows(settings.get("dashboard_auth.session_audit_path", "data/logs/dashboard_sessions.jsonl"))})
                    elif parsed.path == "/api/auth/config-audit":
                        from optionedge_ai.realtime_dashboard.auth.audit_viewer import config_audit_rows
                        self._json({"status": "OK", "rows": config_audit_rows(config_audit_path)})
                    elif parsed.path == "/api/auth/credential-audit":
                        self._json({"status": "OK", "rows": credential_audit_rows(credential_vault_config.audit_log_path)})
                    elif parsed.path == "/api/auth/config-governance":
                        record = self._current_auth_record()
                        if not self._require_permission(record, "admin.config.view"):
                            return
                        role = record.role if record else "VIEWER"
                        username = record.username if record else "guest"
                        payload = config_governance_payload(config_workflow, role=role, username=username, session_available=bool(record))
                        if record:
                            session_audit.write("CONFIG_GOVERNANCE_VIEWED", runtime_manager.sessions.get(record.runtime_session_id) or runtime_manager.create_session(record.user_id, record.username, record.role, start_market_scan=False), extra={"auth_session_id": record.auth_session_id})
                        self._json(payload)
                    elif parsed.path == "/api/auth/runtime-status":
                        record = self._current_auth_record()
                        if not record:
                            self._json({
                                "status": "OK",
                                "auth_session_valid": False,
                                "runtime_bound": False,
                                "runtime_status": "NOT_AUTHENTICATED",
                                "developer_flow_preserved": (not runtime_binding_config.enabled) or (not auth_config.enabled),
                                "broker_order_call": False,
                                "runtime_profile": runtime_profile.to_public_dict(),
                            })
                        else:
                            status_payload = runtime_adapter.runtime_status(record.auth_session_id)
                            session_audit.write("RUNTIME_STATUS_CHECKED", runtime_manager.sessions.get(record.runtime_session_id) or runtime_manager.create_session(record.user_id, record.username, record.role, start_market_scan=False), extra={"auth_session_id": record.auth_session_id, "runtime_status": status_payload.get("runtime_status")})
                            self._json({
                                "status": "OK",
                                "auth_session_valid": True,
                                "runtime_bound": bool(status_payload.get("runtime_bound")),
                                "runtime_status": status_payload.get("runtime_status", "NOT_BOUND"),
                                "trading_mode": status_payload.get("trading_mode", ""),
                                "selected_symbols": status_payload.get("selected_symbols", []),
                                "cleanup_status": status_payload.get("cleanup_status", ""),
                                "developer_flow_preserved": False,
                                "broker_order_call": False,
                                "binding": status_payload,
                                "runtime_profile": runtime_profile.to_public_dict(),
                            })
                    elif parsed.path == "/api/auth/runtime-control":
                        record = self._current_auth_record()
                        if not self._require_permission(record, "runtime.view"):
                            return
                        role = record.role if record else "VIEWER"
                        username = record.username if record else "guest"
                        auth_session_id = record.auth_session_id if record else ""
                        audit_rows = runtime_binding_store.list_all()[-50:] if hasattr(runtime_binding_store, "list_all") else []
                        payload = runtime_control_payload(
                            adapter=runtime_adapter,
                            auth_session_id=auth_session_id,
                            requester_role=role,
                            requester_username=username,
                            auth_session_valid=bool(record),
                            developer_flow_preserved=False,
                            audit_rows=audit_rows,
                        )
                        if record:
                            session_audit.write("RUNTIME_CONTROL_VIEWED", runtime_manager.sessions.get(record.runtime_session_id) or runtime_manager.create_session(record.user_id, record.username, record.role, start_market_scan=False), extra={"auth_session_id": record.auth_session_id, "runtime_status": payload.runtime.status})
                        self._json({"status": payload.status, "auth_session_valid": bool(record), **payload.to_dict()})
                    elif parsed.path == "/api/dashboard/page-registry":
                        self._json(service.dashboard_page_api_registry_payload())
                    elif parsed.path == "/api/dashboard/performance":
                        self._json(service.dashboard_performance_payload())
                    elif parsed.path == "/api/dashboard/visibility-health":
                        q = self._query(parsed)
                        self._json(service.dashboard_visibility_health_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument")))
                    elif parsed.path == "/api/dashboard/shell":
                        q = self._query(parsed)
                        payload = service.dashboard_shell_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        payload["runtime_profile"] = runtime_profile.to_public_dict()
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/render-health":
                        q = self._query(parsed)
                        self._json(service.dashboard_render_health_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"), q.get("page")))
                    elif parsed.path == "/api/dashboard/page-health":
                        q = self._query(parsed)
                        self._json(service.dashboard_page_health_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument")))
                    elif parsed.path.startswith("/api/dashboard/page/"):
                        q = self._query(parsed)
                        page_id = parsed.path.rsplit("/", 1)[-1]
                        payload = service.dashboard_page_payload(
                            page_id,
                            q.get("start"),
                            q.get("end"),
                            q.get("mode"),
                            q.get("instrument"),
                            q.get("limit"),
                        )
                        status = 404 if payload.get("status") == "ERROR" else 200
                        self._json(payload, status=status)
                    elif parsed.path == "/api/dashboard/unified-cockpit":
                        q = self._query(parsed)
                        payload = service.unified_cockpit_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/execution-truth":
                        q = self._query(parsed)
                        payload = service.execution_truth_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/position-risk":
                        q = self._query(parsed)
                        payload = service.position_risk_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/option-chain-pro":
                        q = self._query(parsed)
                        payload = service.option_chain_pro_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"), q.get("expiry"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/strategy-scenario":
                        q = self._query(parsed)
                        payload = service.strategy_scenario_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/zone-oi-flow":
                        q = self._query(parsed)
                        payload = service.zone_oi_flow_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/backtest-replay-trust":
                        q = self._query(parsed)
                        payload = service.backtest_replay_trust_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/trade-review-journal":
                        q = self._query(parsed)
                        payload = service.trade_review_journal_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/alert-center":
                        q = self._query(parsed)
                        payload = service.alert_center_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/user-guide":
                        q = self._query(parsed)
                        payload = service.dashboard_guidance_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"), q.get("role"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/production-readiness":
                        q = self._query(parsed)
                        payload = service.production_readiness_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard/full-summary":
                        q = self._query(parsed)
                        page_id = str(q.get("page_id") or "").strip()
                        if not page_id:
                            self._json({
                                "status": "ERROR",
                                "error": "PAGE_ID_REQUIRED_FOR_FULL_SUMMARY",
                                "dashboard_behavior": "FULL_SUMMARY_EXPLICIT_GLOBAL_ENDPOINT_ONLY",
                                "dashboard_full_payload_call": False,
                                "broker_kite_call": False,
                                "telegram_api_call": False,
                                "order_api_call": False,
                                "decision_recompute_from_dashboard": False,
                                "message": "Use /api/dashboard/page/{page_id} for page clicks. Full summary requires an explicit page_id diagnostic tag.",
                            })
                            return
                        payload = service.dashboard_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        payload["request_page_id"] = page_id
                        payload["dashboard_behavior"] = "FULL_SUMMARY_EXPLICIT_GLOBAL_ENDPOINT_ONLY"
                        payload["dashboard_full_payload_call"] = True
                        payload["runtime_profile"] = runtime_profile.to_public_dict()
                        self._json(payload)
                    elif parsed.path == "/api/summary":
                        q = self._query(parsed)
                        payload = service.dashboard_shell_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        payload["runtime_profile"] = runtime_profile.to_public_dict()
                        self._json(payload)
                    elif parsed.path == "/api/table":
                        q = self._query(parsed)
                        payload = service.table_payload(q.get("name", "trade_audit"), q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"), limit=int(q.get("limit", 500)))
                        self._json(payload)
                    elif parsed.path == "/api/live-chart":
                        q = self._query(parsed)
                        payload = service.live_chart_payload(q.get("instrument", "NIFTY"), q.get("timeframe"), q.get("start"), q.get("end"))
                        self._json(payload)
                    elif parsed.path == "/api/date-backtest":
                        q = self._query(parsed)
                        payload = service.datewise_backtest_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        self._json(payload)
                    elif parsed.path == "/api/backtest-replay-pro":
                        q = self._query(parsed)
                        payload = service.backtest_replay_pro_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        self._json(payload)
                    elif parsed.path == "/api/backtest-source-data":
                        q = self._query(parsed)
                        payload = service.backtest_source_data_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        self._json(payload)
                    elif parsed.path == "/api/backtest-input-status":
                        q = self._query(parsed)
                        payload = service.backtest_input_status_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        self._json(payload)
                    elif parsed.path == "/api/option-replay-source-data":
                        q = self._query(parsed)
                        payload = service.option_replay_source_data_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        self._json(payload)
                    elif parsed.path == "/api/backtest-source-download":
                        q = self._query(parsed)
                        payload = service.backtest_source_data_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        if payload.get("status") == "OK" and payload.get("rows"):
                            self._csv_download(payload.get("rows", []), filename=f"{payload.get('instrument','NIFTY')}_{payload.get('date','selected')}_1m_kite.csv")
                        else:
                            self._download_json(payload, filename="backtest_source_fetch_status.json")
                    elif parsed.path == "/api/option-replay-source-download":
                        q = self._query(parsed)
                        payload = service.option_replay_source_data_payload(q.get("instrument", "NIFTY"), q.get("start") or q.get("date"))
                        if payload.get("status") == "OK" and payload.get("rows"):
                            self._csv_download(payload.get("rows", []), filename=f"{payload.get('instrument','NIFTY')}_{payload.get('date','selected')}_option_premiums_kite.csv")
                        else:
                            self._download_json(payload, filename="option_replay_source_fetch_status.json")
                    elif parsed.path == "/api/performance-analytics":
                        q = self._query(parsed)
                        payload = service.performance_analytics_payload(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"))
                        self._json(payload)
                    elif parsed.path == "/api/dashboard-report":
                        q = self._query(parsed)
                        body = service.dashboard_excel_report(q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"), q.get("timeframe"))
                        filename = f"OptionEdge_AI_dashboard_report_{q.get('instrument','NIFTY')}_{q.get('start','') or 'selected'}_{q.get('end','') or 'range'}.xlsx"
                        self._xlsx_download(body, filename=filename)
                    elif parsed.path == "/api/current-symbol-report":
                        q = self._query(parsed)
                        inst = q.get("instrument") or "NIFTY"
                        body = service.dashboard_excel_report(q.get("start"), q.get("end"), q.get("mode"), inst, q.get("timeframe"))
                        filename = f"OptionEdge_AI_{inst}_current_symbol_report_{q.get('start','') or 'selected'}_{q.get('end','') or 'range'}.xlsx"
                        self._xlsx_download(body, filename=filename)
                    elif parsed.path == "/api/dashboard-command":
                        self._json({"status": "REJECTED", "message": "Dashboard commands require POST with local safety/auth checks."}, status=405)
                    elif parsed.path == "/api/download":
                        q = self._query(parsed)
                        payload = service.table_payload(q.get("name", "trade_audit"), q.get("start"), q.get("end"), q.get("mode"), q.get("instrument"), limit=int(q.get("limit", 5000)))
                        fmt = str(q.get("format", "json")).lower()
                        if fmt == "csv":
                            self._csv_download(payload.get("rows", []), filename=(q.get("name", "data").replace(":", "_") + ".csv"))
                        else:
                            self._download_json(payload, filename=(q.get("name", "data").replace(":", "_") + ".json"))
                    elif parsed.path == "/api/static-report":
                        q = self._query(parsed)
                        result = ValidationDashboardRunner(settings).run(
                            start=q.get("start"),
                            end=q.get("end"),
                            mode=q.get("mode"),
                            instrument=q.get("instrument"),
                            output_dir=settings.get("validation_dashboard.output_dir", "data/reports/validation_dashboard"),
                        )
                        html_path = Path(result.html_path)
                        self._html(html_path.read_text(encoding="utf-8") if html_path.exists() else json.dumps(result.to_dict(), indent=2))
                    elif parsed.path == "/api/health":
                        self._json({"status": "OK"})
                    else:
                        self.send_response(404); self.end_headers(); self.wfile.write(b"Not found")
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, socket.timeout):
                    # Browser refresh/close can abort localhost requests while a
                    # large dashboard payload is being written. This is not a
                    # trading error and should never spam the console or crash
                    # the threaded dashboard handler.
                    return
                except Exception as exc:
                    try:
                        self._json({"error": str(exc)}, status=500)
                    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, socket.timeout, OSError):
                        return

            def do_POST(self):  # noqa: N802 - stdlib API name
                parsed = urlparse(self.path)
                try:
                    if parsed.path in {"/api/auth/login", "/api/auth/register", "/api/auth/logout", "/api/auth/heartbeat", "/api/auth/runtime-stop"}:
                        payload_in = self._read_post_payload(parsed)
                        if parsed.path == "/api/auth/register":
                            req = RegistrationRequest(
                                display_name=str(payload_in.get("display_name", "")),
                                username=str(payload_in.get("username", "")),
                                password=str(payload_in.get("password", "")),
                                confirm_password=str(payload_in.get("confirm_password", "")),
                                broker=str(payload_in.get("broker", "Zerodha")),
                                access_code="",
                                kite_api_key=str(payload_in.get("kite_api_key", "")),
                                kite_api_secret=str(payload_in.get("kite_api_secret", "")),
                                telegram_bot_token=str(payload_in.get("telegram_bot_token", "")),
                                telegram_chat_id=str(payload_in.get("telegram_chat_id", "")),
                                default_mode=str(payload_in.get("default_mode", "PAPER")),
                                selected_symbols=str(payload_in.get("selected_symbols", "NIFTY,BANKNIFTY")),
                                requested_role=str(payload_in.get("requested_role", "TRADER")),
                            )
                            user = user_store.register(req, password_policy=auth_config.password_policy)
                            static_updates = {}
                            static_config_updated = False
                            if any(str(payload_in.get(k, "")).strip() for k in ("kite_api_key", "kite_api_secret", "telegram_bot_token", "telegram_chat_id", "default_mode", "selected_symbols")):
                                updater = SafeYamlConfigUpdater(settings.get("dashboard_auth.config_path", "config/app_config.yaml"))
                                static_updates = updater.build_static_onboarding_updates(
                                    broker=str(payload_in.get("broker", "Zerodha")),
                                    kite_api_key=str(payload_in.get("kite_api_key", "")),
                                    kite_api_secret=str(payload_in.get("kite_api_secret", "")),
                                    telegram_bot_token=str(payload_in.get("telegram_bot_token", "")),
                                    telegram_chat_id=str(payload_in.get("telegram_chat_id", "")),
                                    default_mode=str(payload_in.get("default_mode", "PAPER")),
                                    selected_symbols=str(payload_in.get("selected_symbols", "NIFTY,BANKNIFTY")),
                                )
                                if static_updates:
                                    result = updater.apply_updates(static_updates, actor=user.username, audit_log_path=config_audit_path)
                                    static_config_updated = result.status == "UPDATED"
                                    static_updates = result.masked_updates
                            self._json({"status": "REGISTERED", "user": user.public_dict(), "first_admin_bootstrap": user.role == "ADMIN", "static_config_updated": static_config_updated, "masked_static_updates": static_updates})
                            return
                        if parsed.path == "/api/auth/login":
                            username = str(payload_in.get("username", ""))
                            password = str(payload_in.get("password", ""))
                            ip_addr = self.client_address[0] if self.client_address else ""
                            if login_attempt_guard.is_locked(username):
                                self._json({"status": "REJECTED", "message": login_attempt_guard.public_failure_message}, status=423)
                                return
                            user = user_store.authenticate(username, password)
                            if user is None:
                                login_attempt_guard.record_failed_attempt(
                                    username,
                                    max_failures=auth_config.login_lockout_max_failures,
                                    lockout_minutes=auth_config.login_lockout_minutes,
                                    ip_address=ip_addr,
                                )
                                self._json({"status": "REJECTED", "message": login_attempt_guard.public_failure_message}, status=401)
                                return
                            login_attempt_guard.record_success(username, ip_address=ip_addr)
                            config_updated = False
                            masked_updates = {}
                            config_update_error = ""
                            if payload_in.get("access_code"):
                                updater = SafeYamlConfigUpdater(settings.get("dashboard_auth.config_path", "config/app_config.yaml"))
                                # Login accepts only the daily Kite access code/token. Static broker and Telegram credentials belong to registration/settings.
                                updates = {"broker.access_token": str(payload_in.get("access_code", "")).strip()}
                                try:
                                    result = updater.apply_updates(updates, actor=user.username, audit_log_path=config_audit_path)
                                    config_updated = result.status == "UPDATED"
                                    masked_updates = result.masked_updates
                                except OSError as exc:
                                    config_update_error = f"{exc.__class__.__name__}: {exc}"
                            requested_mode = str(payload_in.get("mode", runtime_binding_config.default_mode or "PAPER")).upper()
                            if runtime_binding_config.force_paper_for_trader and str(user.role).upper() == "TRADER" and requested_mode == "LIVE":
                                requested_mode = "PAPER"
                            session = runtime_manager.create_session(
                                user_id=user.user_id,
                                username=user.username,
                                role=user.role,
                                ip_address=ip_addr,
                                browser_user_agent=str(self.headers.get("User-Agent", "")),
                                broker_selected=str(payload_in.get("broker", user.broker or "Zerodha")),
                                mode_selected=requested_mode,
                                config_updated=config_updated,
                                start_market_scan=False,
                            )
                            auth_token, auth_record = auth_session_store.create_session_token(
                                user_id=user.user_id,
                                username=user.username,
                                role=user.role,
                                ttl_minutes=auth_config.session_ttl_minutes,
                                runtime_session_id=session.session_id,
                            )
                            session_audit.write("AUTH_SESSION_CREATED", session, extra={"auth_session_id": auth_record.auth_session_id, "session_token": auth_token})
                            selected_symbols_raw = payload_in.get("selected_symbols") or runtime_binding_config.selected_symbols
                            if isinstance(selected_symbols_raw, str):
                                selected_symbols = [s.strip().upper() for s in selected_symbols_raw.split(",") if s.strip()]
                            else:
                                selected_symbols = [str(s).upper() for s in selected_symbols_raw]
                            startup_request = build_runtime_startup_request(
                                session_id=session.session_id,
                                auth_session_id=auth_record.auth_session_id,
                                user_id=user.user_id,
                                username=user.username,
                                role=user.role,
                                broker=str(payload_in.get("broker", user.broker or "Zerodha")),
                                trading_mode=requested_mode,
                                selected_symbols=selected_symbols,
                                config_updated=config_updated,
                                requested_by_ip=ip_addr,
                                user_agent=str(self.headers.get("User-Agent", "")),
                                runtime_policy=runtime_binding_config.policy,
                                approval_required=requested_mode == "LIVE",
                            )
                            session_audit.write("RUNTIME_START_REQUESTED", session, extra={"auth_session_id": auth_record.auth_session_id, "runtime_startup_request": startup_request.safe_dict()})
                            runtime_result = runtime_adapter.start_runtime(
                                startup_request,
                                config_valid=bool(config_updated or not payload_in.get("access_code")),
                            ) if runtime_binding_config.enabled and runtime_binding_config.start_after_login else runtime_adapter.validate_start_request(startup_request, config_valid=True)
                            session_audit.write(runtime_result.audit_event, session, extra={"auth_session_id": auth_record.auth_session_id, "runtime_result": runtime_result.to_dict()})
                            if runtime_result.allowed and runtime_result.runtime_status in {"RUNNING", "DRY_RUN_ONLY"}:
                                session.market_scan_started = runtime_result.runtime_status == "RUNNING"
                                session.background_process_cleanup_status = runtime_result.runtime_status
                            cookie_header = build_auth_cookie_header(
                                auth_config.session_cookie_name,
                                auth_token,
                                max_age_seconds=auth_config.session_ttl_minutes * 60,
                                secure=auth_config.cookie_secure,
                            )
                            self._json(
                                {
                                    "status": "LOGIN_OK",
                                    "session": session.to_dict(),
                                    "auth_session_id": auth_record.auth_session_id,
                                    "role_context": {"role_context_available": True, "developer_flow_preserved": False, "role": user.role},
                                    "runtime_binding": runtime_result.to_dict(),
                                    "masked_config_updates": masked_updates,
                                    "config_update_error": config_update_error,
                                    "redirect": "/dashboard",
                                },
                                headers={"Set-Cookie": cookie_header},
                            )
                            return
                        if parsed.path == "/api/auth/heartbeat":
                            token = read_cookie_value(self.headers, auth_config.session_cookie_name)
                            record = auth_session_store.validate_session_token(token) if token else None
                            session_id = str(payload_in.get("session_id", "")) or (record.runtime_session_id if record else "")
                            active = runtime_manager.heartbeat(session_id) if session_id else None
                            expired = runtime_manager.expire_inactive_sessions(int(payload_in.get("heartbeat_timeout_seconds", 30)))
                            self._json({"status": "OK", "auth_valid": bool(record), "active": active.to_dict() if active else None, "expired": [s.to_dict() for s in expired]})
                            return
                        if parsed.path in {"/api/auth/runtime-control/refresh"}:
                            token = read_cookie_value(self.headers, auth_config.session_cookie_name)
                            record = auth_session_store.validate_session_token(token) if token else None
                            if not record and auth_config.enabled and auth_config.require_auth_for_dashboard:
                                self._json({"status": "LOGIN_REQUIRED", "developer_flow_preserved": False}, status=401)
                                return
                            role = record.role if record else "DEVELOPER_SUPPORT"
                            username = record.username if record else "developer"
                            payload = runtime_control_payload(
                                adapter=runtime_adapter,
                                auth_session_id=record.auth_session_id if record else "",
                                requester_role=role,
                                requester_username=username,
                                auth_session_valid=bool(record),
                                developer_flow_preserved=(not runtime_binding_config.enabled) or (not auth_config.enabled) or (not auth_config.require_auth_for_dashboard),
                                audit_rows=runtime_binding_store.list_all()[-50:] if hasattr(runtime_binding_store, "list_all") else [],
                            )
                            if record:
                                session_audit.write("RUNTIME_CONTROL_REFRESHED", runtime_manager.sessions.get(record.runtime_session_id) or runtime_manager.create_session(record.user_id, record.username, record.role, start_market_scan=False), extra={"auth_session_id": record.auth_session_id, "runtime_status": payload.runtime.status})
                            self._json({"status": payload.status, **payload.to_dict()})
                            return
                        if parsed.path in {"/api/auth/runtime-control/stop", "/api/auth/runtime-stop"}:
                            token = read_cookie_value(self.headers, auth_config.session_cookie_name)
                            record = auth_session_store.validate_session_token(token) if token else None
                            if not record:
                                self._json({"status": "LOGIN_REQUIRED", "runtime_stopped": False}, status=401)
                                return
                            if not self._require_permission(record, "runtime.paper_stop"):
                                return
                            current_payload = runtime_control_payload(
                                adapter=runtime_adapter,
                                auth_session_id=record.auth_session_id,
                                requester_role=record.role,
                                requester_username=record.username,
                                auth_session_valid=True,
                                developer_flow_preserved=False,
                            )
                            if not role_can_stop_runtime(record.role, owner_username=current_payload.runtime.username, requester_username=record.username):
                                session = runtime_manager.sessions.get(record.runtime_session_id)
                                if session:
                                    session_audit.write("RUNTIME_CONTROL_STOP_DENIED", session, extra={"auth_session_id": record.auth_session_id, "role": record.role})
                                self._json({"status": "FORBIDDEN", "runtime_stopped": False, "reason": "ROLE_NOT_ALLOWED_TO_STOP_RUNTIME"}, status=403)
                                return
                            session = runtime_manager.sessions.get(record.runtime_session_id)
                            if session:
                                session_audit.write("RUNTIME_CONTROL_STOP_REQUESTED", session, extra={"auth_session_id": record.auth_session_id})
                                session_audit.write("RUNTIME_CONTROL_GRACEFUL_STAGE_UPDATED", session, extra={"stage": "STOP_REQUESTED", "auth_session_id": record.auth_session_id})
                            runtime_result = runtime_adapter.stop_runtime(record.auth_session_id, graceful=True, force_after_timeout=True, stop_reason=str(payload_in.get("stop_reason", "MANUAL_RUNTIME_STOP")))
                            if session:
                                event_name = "RUNTIME_CONTROL_STOP_COMPLETED" if runtime_result.allowed else "RUNTIME_CONTROL_STOP_FAILED"
                                session_audit.write(event_name, session, extra={"auth_session_id": record.auth_session_id, "runtime_result": runtime_result.to_dict()})
                                session_audit.write(runtime_result.audit_event, session, extra={"auth_session_id": record.auth_session_id, "runtime_result": runtime_result.to_dict()})
                            self._json({"status": runtime_result.status, "runtime_result": runtime_result.to_dict(), "runtime_status": runtime_adapter.runtime_status(record.auth_session_id)})
                            return
                        if parsed.path == "/api/auth/logout":
                            session_id = str(payload_in.get("session_id", ""))
                            token = read_cookie_value(self.headers, auth_config.session_cookie_name)
                            record = auth_session_store.validate_session_token(token) if token else None
                            if record and not session_id:
                                session_id = record.runtime_session_id
                            # Logout is an auth/session action only in v11_28_119.
                            # It must not clear config tokens or stop/modify trading runtime from the avatar menu.
                            runtime_result = None
                            if token:
                                auth_session_store.revoke_session_token(token)
                            closed = runtime_manager.logout(session_id, logout_type=str(payload_in.get("logout_type", "MANUAL"))) if session_id else None
                            if closed:
                                session_audit.write("AUTH_SESSION_REVOKED", closed, extra={"auth_session_id": record.auth_session_id if record else "", "runtime_result": runtime_result.to_dict() if runtime_result else {}})
                            clear_cookie = build_clear_auth_cookie_header(auth_config.session_cookie_name, secure=auth_config.cookie_secure)
                            self._json({
                                "status": "LOGOUT_OK" if (closed or token) else "NO_SESSION",
                                "session": closed.to_dict() if closed else None,
                                "runtime_result": None,
                                "config_token_cleared": False,
                                "users_deleted": False,
                                "runtime_modified": False,
                                "admin_direct_note": "Admin-direct may re-inject a local developer session while the server is launched with admin-direct mode.",
                            }, headers={"Set-Cookie": clear_cookie})
                            return


                    if parsed.path.startswith("/api/auth/config-governance"):
                        payload_in = self._read_post_payload(parsed)
                        token = read_cookie_value(self.headers, auth_config.session_cookie_name)
                        record = auth_session_store.validate_session_token(token) if token else None
                        if config_governance_config.enabled and auth_config.enabled and auth_config.require_auth_for_dashboard and not record:
                            self._json({"status": "LOGIN_REQUIRED", "developer_flow_preserved": False}, status=401)
                            return
                        role = record.role if record else "DEVELOPER_SUPPORT"
                        username = record.username if record else "developer"
                        user_id = record.user_id if record else "developer"
                        if parsed.path == "/api/auth/config-governance/request":
                            updates = payload_in.get("updates") if isinstance(payload_in.get("updates"), dict) else {k: v for k, v in payload_in.items() if k not in {"config_path", "change_type"}}
                            if not config_governance_config.enabled and config_governance_config.allow_developer_bypass_when_disabled:
                                self._json({"status": "GOVERNANCE_DISABLED", "developer_flow_preserved": True, "request_created": False})
                                return
                            req = config_workflow.create_change_request(
                                actor_user_id=user_id, actor_username=username, actor_role=role,
                                config_path=str(payload_in.get("config_path") or settings.get("dashboard_auth.config_path", "config/app_config.yaml")),
                                updates=updates, change_type=str(payload_in.get("change_type", "UPDATE")),
                            )
                            self._json({"status": "REQUEST_CREATED", "request": req.to_dict(include_updates=True)})
                            return
                        request_id = str(payload_in.get("request_id", ""))
                        if str(role).upper() != "ADMIN":
                            self._json({"status": "DENIED", "reason": "ADMIN_REQUIRED", "broker_kite_call": False, "telegram_api_call": False, "order_api_call": False}, status=403)
                            return
                        if parsed.path == "/api/auth/config-governance/approve":
                            req = config_workflow.approve(request_id, username)
                            self._json({"status": "APPROVED", "request": req.to_dict(include_updates=False)})
                            return
                        if parsed.path == "/api/auth/config-governance/reject":
                            req = config_workflow.reject(request_id, username, str(payload_in.get("reason", "Rejected by admin")))
                            self._json({"status": "REJECTED", "request": req.to_dict(include_updates=False)})
                            return
                        if parsed.path == "/api/auth/config-governance/apply":
                            req = config_workflow.apply(request_id, username)
                            self._json({"status": "APPLIED", "request": req.to_dict(include_updates=False)})
                            return
                        if parsed.path == "/api/auth/config-governance/rollback":
                            result = config_workflow.rollback(request_id, username)
                            self._json(result)
                            return
                        self._json({"status": "REJECTED", "message": "Unsupported config governance endpoint"}, status=404)
                        return


                    if parsed.path != "/api/dashboard-command":
                        self._json({"status": "REJECTED", "message": "Unsupported POST endpoint"}, status=404)
                        return
                    if not self._dashboard_command_auth_ok():
                        self._json({"status": "REJECTED", "message": "Dashboard command blocked by local/auth governance"}, status=403)
                        return
                    payload_in = self._read_post_payload(parsed)
                    if not isinstance(payload_in, dict):
                        payload_in = {}
                    q = {k: str(v) for k, v in payload_in.items() if v not in (None, "", "ALL")}
                    payload = service.institutional_live_safety.submit_dashboard_command(q.get("command", "REQUEST_DETAILS"), q.get("instrument", "NIFTY"), q)
                    self._json(payload)
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, socket.timeout):
                    return
                except Exception as exc:
                    try:
                        self._json({"error": str(exc)}, status=500)
                    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, socket.timeout, OSError):
                        return

            def _read_post_payload(self, parsed):
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length).decode("utf-8") if length else "{}"
                content_type = str(self.headers.get("Content-Type", ""))
                if "application/json" in content_type:
                    try:
                        payload = json.loads(body or "{}")
                        return payload if isinstance(payload, dict) else {}
                    except Exception:
                        return {}
                if body:
                    raw = parse_qs(body)
                    return {k: v[-1] for k, v in raw.items() if v}
                return self._query(parsed)

            def log_message(self, fmt, *args):  # keep terminal clean
                return


            def _session_identity(self, record):
                user = user_store.get_by_username(getattr(record, "username", "")) if record else None
                status_payload = {}
                try:
                    status_payload = runtime_adapter.runtime_status(record.auth_session_id) if record else {}
                except Exception:
                    status_payload = {}
                return build_dashboard_session_identity(
                    record=record,
                    runtime_profile=runtime_profile,
                    user=user,
                    runtime_status=str(status_payload.get("runtime_status") or runtime_profile.scan_status),
                    admin_direct=bool(runtime_profile.auth_mode == "admin-direct" and record is admin_auth_record),
                )

            def _forbidden_response(self, permission: str, record, *, browser: bool = False):
                role = getattr(record, "role", "UNAUTHENTICATED") if record else "UNAUTHENTICATED"
                auth_mode = "ADMIN_DIRECT" if (runtime_profile.auth_mode == "admin-direct" and record is admin_auth_record) else ("LOGIN" if record else "LOGIN")
                if browser:
                    self._html(
                        """<html><head><title>Access Denied</title><style>body{background:#06111f;color:#dbe8f8;font-family:Segoe UI,Arial;padding:40px}.card{max-width:720px;border:1px solid #29415f;border-radius:14px;background:#0b1a2c;padding:24px}.bad{color:#ff7373}</style></head><body><div class='card'><h1 class='bad'>Access Denied</h1><p>This dashboard section requires permission: <b>""" + str(permission) + """</b></p><p>Your role: <b>""" + str(role) + """</b> · Auth: <b>""" + str(auth_mode) + """</b></p><p>No trading, broker, Telegram, or config action was performed.</p></div></body></html>""",
                        status=403,
                    )
                else:
                    self._json({"status": "FORBIDDEN", "required_permission": permission, "user_role": role, "auth_mode": auth_mode}, status=403)

            def _require_permission(self, record, permission: str, *, browser: bool = False) -> bool:
                if not record:
                    self._login_required_response("/api/permission-check" if not browser else "/dashboard")
                    return False
                admin_direct = bool(runtime_profile.auth_mode == "admin-direct" and record is admin_auth_record)
                if not has_permission(getattr(record, "role", "VIEWER"), permission, admin_direct=admin_direct):
                    self._forbidden_response(permission, record, browser=browser)
                    return False
                return True

            def _permission_for_path(self, path: str) -> str:
                if path in {"/admin/users"}:
                    return "admin.users.view"
                if path in {"/api/auth/config-governance"}:
                    return "admin.config.view"
                if path in {"/api/auth/session-audit", "/api/auth/credential-audit", "/api/auth/config-audit"}:
                    return "dashboard.view_audit_logs"
                if path in {"/api/auth/runtime-control"} or path.startswith("/api/auth/runtime-control") or path in {"/api/auth/runtime-stop"}:
                    return "runtime.view"
                if path in {"/api/dashboard-report", "/api/current-symbol-report", "/api/download", "/api/static-report"}:
                    return "dashboard.view_reports"
                if path.startswith("/api/dashboard/page/"):
                    page_id = path.rsplit("/", 1)[-1]
                    if page_id in {"userrights"}:
                        return "admin.users.view"
                    if page_id in {"configgovernance"}:
                        return "admin.config.view"
                    if page_id in {"runtimecontrol"}:
                        return "runtime.view"
                    if page_id in {"papermarketvalidation"}:
                        return "dashboard.view_reports"
                    if "audit" in page_id or page_id in {"compliancegovernance"}:
                        return "dashboard.view_audit_logs"
                return "dashboard.view"

            def _dashboard_get_requires_auth(self, path: str) -> bool:
                """Return True when a dashboard/user-rights GET route must have a session.

                Phase 5-11 implemented login/RBAC foundations, but later dashboard
                routes could still expose JSON/export data while auth was enabled.
                This guard is deliberately route-level and read-only: it does not
                call broker/Kite, does not start runtime and does not mutate config.
                """

                if runtime_profile.auth_mode == "admin-direct":
                    return False
                if runtime_profile.auth_mode == "login":
                    # Login mode is selected explicitly by VS Code/CLI; protect browser/dashboard data routes even if old YAML auth flags are missing.
                    pass
                elif not (auth_config.enabled and auth_config.require_auth_for_dashboard):
                    return False
                public_paths = {
                    "/login",
                    "/api/health",
                    "/api/auth/bootstrap-status",
                    "/api/auth/roles",
                }
                if path in public_paths:
                    return False
                if path == "/admin/users":
                    return True
                if path.startswith("/api/auth/"):
                    return True
                if path.startswith("/api/dashboard"):
                    return True
                protected_api_exact = {
                    "/api/summary", "/api/table", "/api/live-chart",
                    "/api/date-backtest", "/api/backtest-replay-pro",
                    "/api/backtest-source-data", "/api/backtest-input-status",
                    "/api/option-replay-source-data", "/api/backtest-source-download",
                    "/api/option-replay-source-download", "/api/performance-analytics",
                    "/api/dashboard-report", "/api/current-symbol-report",
                    "/api/download", "/api/static-report",
                }
                return path in protected_api_exact

            def _dashboard_command_auth_ok(self) -> bool:
                client_host = (self.client_address[0] if self.client_address else "") or ""
                loopback_hosts = {"127.0.0.1", "::1", "localhost"}
                if client_host not in loopback_hosts and bool(settings.get("dashboard_server.block_commands_from_non_loopback", True)):
                    return False
                expected = str(settings.get("dashboard_server.command_token", "") or os.getenv(str(settings.get("dashboard_server.command_token_env", "OPTIONEDGE_DASHBOARD_COMMAND_TOKEN")), "") or "")
                if expected:
                    supplied = str(self.headers.get("X-OptionEdge-Command-Token") or "")
                    return supplied == expected
                return bool(settings.get("dashboard_server.allow_local_commands_without_token", True)) and client_host in loopback_hosts

            def _safe_write(self, body: bytes) -> bool:
                try:
                    self.end_headers()
                    self.wfile.write(body)
                    return True
                except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, socket.timeout, OSError):
                    return False

            def _current_auth_record(self):
                if runtime_profile.auth_mode == "admin-direct" and admin_auth_record is not None:
                    return admin_auth_record
                token = read_cookie_value(self.headers, auth_config.session_cookie_name)
                if not token:
                    return None
                record = auth_session_store.validate_session_token(token)
                if record is None:
                    return None
                session_id = getattr(record, "runtime_session_id", "")
                if session_id and session_id in runtime_manager.sessions:
                    runtime_manager.heartbeat(session_id)
                return record

            def _query(self, parsed):
                raw = parse_qs(parsed.query)
                return {k: v[-1] for k, v in raw.items() if v and v[-1] not in {"", "ALL"}}

            def _is_api_route(self, path: str) -> bool:
                return str(path or "").startswith("/api/")

            def _login_required_response(self, path: str):
                """Render login page for browser routes; JSON is only for API/AJAX routes."""
                if self._is_api_route(path):
                    self._json({"status": "LOGIN_REQUIRED", "auth_required": True, "developer_flow_preserved": False}, status=401)
                    return
                self._html(
                    render_login_page(
                        first_admin_bootstrap=user_store.needs_first_admin_bootstrap(),
                        credential_vault_enabled=credential_vault_config.enabled,
                    ),
                    status=200,
                )

            def _json(self, payload, status: int = 200, headers: dict | None = None):
                body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                if headers:
                    for name, value in headers.items():
                        self.send_header(str(name), str(value))
                self.send_header("Content-Length", str(len(body)))
                self._safe_write(body)

            def _html(self, html: str, status: int = 200):
                body = html.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Content-Length", str(len(body)))
                self._safe_write(body)

            def _xlsx_download(self, body: bytes, filename: str):
                self.send_response(200)
                self.send_header("Content-Type", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
                self.send_header("Content-Disposition", f"attachment; filename={filename}")
                self.send_header("Content-Length", str(len(body)))
                self._safe_write(body)

            def _download_json(self, payload, filename: str):
                body = json.dumps(payload, ensure_ascii=False, default=str, indent=2).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Disposition", f"attachment; filename={filename}")
                self.send_header("Content-Length", str(len(body)))
                self._safe_write(body)

            def _csv_download(self, rows, filename: str):
                out = io.StringIO()
                if rows:
                    fields = sorted({k for row in rows for k in row.keys()})
                    writer = csv.DictWriter(out, fieldnames=fields, extrasaction="ignore")
                    writer.writeheader(); writer.writerows(rows)
                body = out.getvalue().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/csv; charset=utf-8")
                self.send_header("Content-Disposition", f"attachment; filename={filename}")
                self.send_header("Content-Length", str(len(body)))
                self._safe_write(body)

        return Handler
