from __future__ import annotations
import argparse, json, time
from datetime import datetime, time as dtime
from optionedge_ai.config.settings import Settings
from optionedge_ai.orchestration.app_orchestrator import AppOrchestrator
from optionedge_ai.contracts.models import to_flat_dict
from optionedge_ai.manual_control.manual_override_controller import ManualOverrideController
from optionedge_ai.logging_store.sqlite_trade_store import SqliteTradeAuditStore
from optionedge_ai.alerts.alert_manager import AlertManager
from optionedge_ai.notifications.notification_router import NotificationRouter
from optionedge_ai.validation_dashboard import ValidationDashboardRunner
from optionedge_ai.realtime_dashboard import RealtimeDashboardServer
from optionedge_ai.runtime.market_hours_guard import MarketHoursGuard
from optionedge_ai.logging_store.console_capture import ConsoleCaptureLogger
from optionedge_ai.external_context import ExternalContextAutoUpdater
from optionedge_ai.broker.zerodha_kite_client import ZerodhaKiteClient


def main():
    parser = argparse.ArgumentParser(description="OptionEdge_AI - standalone NIFTY/BANKNIFTY options intelligence tool")
    parser.add_argument('--config', default='config/app_config.yaml')
    parser.add_argument('--once', action='store_true', help='Run one decision cycle')
    parser.add_argument('--refresh-instruments', action='store_true', help='Download/refresh Zerodha instrument master CSV using Kite credentials')
    parser.add_argument('--manual-command', choices=sorted(ManualOverrideController.SUPPORTED), help='Create a manual override command and exit')
    parser.add_argument('--init-trade-db', action='store_true', help='Initialize/upgrade SQLite trade audit database and exit')
    parser.add_argument('--trade-db-summary', action='store_true', help='Print SQLite trade audit summary and exit')
    parser.add_argument('--reason', default='', help='Reason for manual command')
    parser.add_argument('--test-alert', action='store_true', help='Send a test alert through Console/Telegram and alert audit logger')
    parser.add_argument('--test-telegram', action='store_true', help='Send a direct Telegram diagnostics test alert and print notifier status')
    parser.add_argument('--validation-dashboard', action='store_true', help='Generate Paper/Shadow validation dashboard from SQLite/CSV audit logs')
    parser.add_argument('--dashboard-from', dest='dashboard_from', default=None, help='Dashboard start date YYYY-MM-DD')
    parser.add_argument('--dashboard-to', dest='dashboard_to', default=None, help='Dashboard end date YYYY-MM-DD')
    parser.add_argument('--dashboard-mode', default=None, help='Optional mode filter: PAPER, SHADOW, RESTRICTED, LIVE')
    parser.add_argument('--dashboard-instrument', default=None, help='Optional instrument filter: NIFTY or BANKNIFTY')
    parser.add_argument('--dashboard-output', default=None, help='Output directory for dashboard HTML/JSON reports')
    parser.add_argument('--dashboard-server', action='store_true', help='Run modern browser dashboard with date filters, DB tables and live-readiness metrics')
    parser.add_argument('--dashboard-host', default=None, help='Dashboard bind host, default from config or 127.0.0.1')
    parser.add_argument('--dashboard-port', type=int, default=None, help='Dashboard port, default from config or 8765')
    parser.add_argument('--dashboard-no-browser', action='store_true', help='Do not auto-open browser for dashboard server')
    parser.add_argument('--dashboard-auth-mode', choices=['login', 'admin-direct', 'disabled'], default=None, help='Dashboard auth runtime mode: login, admin-direct, or disabled')
    parser.add_argument('--dashboard-landing-page', default=None, help='Dashboard landing page id, e.g. tradingwarroom')
    parser.add_argument('--runtime-mode', choices=['PAPER', 'LIVE'], default=None, help='Runtime mode for dashboard runtime profile')
    parser.add_argument('--auto-start-scan', action='store_true', help='Request safe auto-start of PAPER scan for admin-direct dashboard profile')
    parser.add_argument('--with-dashboard', action='store_true', help='Start browser dashboard in background while running trading cycles')
    parser.add_argument('--refresh-context', action='store_true', help='Force-refresh FII/DII, participant derivatives, global context and configured event context CSVs, then exit')
    parser.add_argument('--validate-runtime-log', default=None, help='Validate a market-hour console log for stage trace, timeout semantics and runtime evidence, then exit')
    parser.add_argument('--validate-runtime-report', default=None, help='Optional markdown output path for --validate-runtime-log')
    args = parser.parse_args()
    if getattr(args, "validate_runtime_log", None):
        from optionedge_ai.validation.runtime_evidence_validator import validate_runtime_log
        report = validate_runtime_log(getattr(args, "validate_runtime_log", None))
        if getattr(args, "validate_runtime_report", None):
            from pathlib import Path as _Path
            out = _Path(getattr(args, "validate_runtime_report", None))
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(report.to_markdown(), encoding='utf-8')
        print(json.dumps({
            'status': 'RUNTIME_LOG_VALIDATED',
            'overall_status': report.overall_status,
            'source_path': report.source_path,
            'events': report.events,
            'report_path': getattr(args, "validate_runtime_report", None) or '',
            'findings': [f.to_dict() for f in report.findings],
        }, indent=2, ensure_ascii=False))
        return
    settings = Settings.load(args.config)
    console_capture = ConsoleCaptureLogger.from_settings(settings).install()
    context_updater = ExternalContextAutoUpdater(settings)

    # Fast-path commands must not boot the full app, dashboard, external context,
    # or heavy audits. This is important during market hours when instrument cache
    # refresh must complete quickly and predictably.
    if args.refresh_instruments:
        if not settings.get("broker.api_key") or not settings.get("broker.access_token"):
            print(json.dumps({
                "status": "BLOCKED_MISSING_KITE_CREDENTIALS",
                "reason": "--refresh-instruments requires broker.api_key and broker.access_token. Blank values are safe for sharing code but cannot download Zerodha instruments.",
                "cache_path": settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),
            }, indent=2, ensure_ascii=False))
            return
        broker = ZerodhaKiteClient(
            settings.get("broker.api_key", ""),
            settings.get("broker.access_token", ""),
            settings.get("execution.allow_real_orders", False),
            settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),
            settings.get("broker.instrument_exchange", "NFO"),
            False,
            settings.get("execution.dry_run_live_orders", False),
            settings.get("execution.live_fill_timeout_seconds", 8),
            settings.get("execution.live_poll_interval_seconds", 0.5),
            settings.get("broker.api_timeout_seconds", 2.0),
            settings,
        )
        try:
            result = broker.refresh_instruments()
        except Exception as exc:
            result = {
                "status": "INSTRUMENT_REFRESH_FAILED",
                "reason": f"{exc.__class__.__name__}: {exc}",
                "cache_path": settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),
                "exchange": settings.get("broker.instrument_exchange", "NFO"),
                "network_dependent": True,
            }
        print(json.dumps(result, indent=2, default=str, ensure_ascii=False))
        return

    if args.refresh_context:
        print(json.dumps(context_updater.refresh_now(reason="cli_force_refresh").to_dict(), indent=2, ensure_ascii=False))
        return
    if bool(settings.get("auto_context_update.run_on_start", True)):
        result = context_updater.refresh_if_due(force=False, reason="process_start")
        print(json.dumps({"status":"EXTERNAL_CONTEXT_AUTO_UPDATE", "result": result.to_dict()}, indent=2, ensure_ascii=False))
    if args.dashboard_server:
        host = args.dashboard_host or settings.get('dashboard_server.host', '127.0.0.1')
        port = int(args.dashboard_port or settings.get('dashboard_server.port', 8765))
        auto_open = (not args.dashboard_no_browser) and bool(settings.get('dashboard_server.auto_open_browser', True))
        RealtimeDashboardServer(settings, host=host, port=port, auto_open=auto_open, dashboard_auth_mode=args.dashboard_auth_mode, dashboard_landing_page=args.dashboard_landing_page, runtime_mode=args.runtime_mode, auto_start_scan=args.auto_start_scan).serve_forever()
        return
    if args.validation_dashboard:
        result = ValidationDashboardRunner(settings).run(
            start=args.dashboard_from,
            end=args.dashboard_to,
            mode=args.dashboard_mode,
            instrument=args.dashboard_instrument,
            output_dir=args.dashboard_output,
        )
        print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
        return
    if args.init_trade_db:
        store = SqliteTradeAuditStore(settings.get('storage.db.url', 'sqlite:///data/optionedge_ai.db'), True)
        print(json.dumps({'status': 'INITIALIZED', 'path': str(store.init_schema())}, indent=2, ensure_ascii=False))
        return
    if args.trade_db_summary:
        store = SqliteTradeAuditStore(settings.get('storage.db.url', 'sqlite:///data/optionedge_ai.db'), True)
        print(json.dumps(store.summarize(), indent=2, default=str, ensure_ascii=False))
        return
    if args.test_telegram:
        router = NotificationRouter(settings)
        alerts = AlertManager(router)
        record = alerts.emit('WARNING', 'TELEGRAM_DIAGNOSTIC', 'OptionEdge_AI Telegram diagnostic test message', metadata={'command': '--test-telegram'})
        print(json.dumps({'status': 'TELEGRAM_TEST_EMITTED', 'alert_id': record.alert_id, 'diagnostics': router.diagnostics()}, indent=2))
        return

    if args.test_alert:
        router = NotificationRouter(settings)
        alerts = AlertManager(router)
        records = [
            alerts.emit('INFO', 'TEST_ALERT', 'OptionEdge_AI INFO test alert from CLI', metadata={'command': '--test-alert', 'purpose': 'telegram_all_alerts_test'}),
            alerts.emit('WARNING', 'CHART_INTELLIGENCE', 'OptionEdge_AI CHART_INTELLIGENCE test alert from CLI', metadata={'command': '--test-alert', 'event_type': 'MANUAL_TELEGRAM_TEST'}),
            alerts.emit('ERROR', 'TEST_ALERT', 'OptionEdge_AI ERROR test alert from CLI', metadata={'command': '--test-alert', 'purpose': 'telegram_all_alerts_test'}),
        ]
        print(json.dumps({'status': 'TEST_ALERTS_EMITTED', 'alert_ids': [r.alert_id for r in records], 'count': len(records)}, indent=2))
        return
    if args.manual_command:
        ctrl = ManualOverrideController(settings.get('manual_control.command_path', 'data/control/manual_command.json'), settings.get('manual_control.audit_path', 'data/control/manual_command_history.jsonl'))
        print(json.dumps({'status': 'CREATED', 'path': str(ctrl.create_command(args.manual_command, args.reason))}, indent=2))
        return
    dashboard_handle = None
    if args.with_dashboard:
        host = args.dashboard_host or settings.get('dashboard_server.host', '127.0.0.1')
        port = int(args.dashboard_port or settings.get('dashboard_server.port', 8765))
        auto_open = (not args.dashboard_no_browser) and bool(settings.get('dashboard_server.auto_open_browser', True))
        dashboard_handle = RealtimeDashboardServer(settings, host=host, port=port, auto_open=auto_open, dashboard_auth_mode=args.dashboard_auth_mode, dashboard_landing_page=args.dashboard_landing_page, runtime_mode=args.runtime_mode, auto_start_scan=args.auto_start_scan).start_background()

    market_guard = MarketHoursGuard(settings)

    app = AppOrchestrator(settings)

    # --once = one scan cycle only. Market-hours guard still applies unless
    # runtime.allow_after_market_analysis is explicitly true. This prevents stale
    # post-close candles from creating chart-intelligence alerts.
    if args.once:
        st = market_guard.should_run_cycle()
        if not st.trading_scan_allowed:
            print(json.dumps({
                'status': 'SCAN_BLOCKED_MARKET_HOURS',
                'reason': st.reason,
                'market_session': st.to_dict(),
                'dashboard_allowed': st.dashboard_allowed,
            }, indent=2, ensure_ascii=False))
            return
        result = app.run_cycle(cycle_id=1)
        payload = _serialize_cycle_result(result)
        print(json.dumps(payload, indent=2, default=str, ensure_ascii=False))
        return

    runtime_cfg = settings.get('runtime', {}) or {}
    continuous = bool(runtime_cfg.get('continuous', True))
    if not continuous:
        result = app.run_cycle(cycle_id=1)
        payload = _serialize_cycle_result(result)
        print(json.dumps(payload, indent=2, default=str, ensure_ascii=False))
        return

    scan_interval = max(5, int(runtime_cfg.get('scan_interval_seconds', 30)))
    max_runtime_minutes = int(runtime_cfg.get('max_runtime_minutes', 360))
    market_close = str(runtime_cfg.get('market_close_time', '15:30'))

    start_status = market_guard.should_start_continuous()
    if not start_status.trading_scan_allowed:
        print(json.dumps({
            'status': 'CONTINUOUS_NOT_STARTED_MARKET_CLOSED',
            'reason': start_status.reason,
            'market_session': start_status.to_dict(),
            'dashboard_allowed': start_status.dashboard_allowed,
            'note': 'Trading scans/chart alerts are blocked outside market hours. Dashboard remains available for analysis when --with-dashboard is used.',
        }, indent=2, ensure_ascii=False))
        _keep_dashboard_alive_after_trading_stop(settings, market_guard, dashboard_handle, start_status.reason)
        return

    print(json.dumps({
        'status': 'CONTINUOUS_STARTED',
        'scan_interval_seconds': scan_interval,
        'max_runtime_minutes': max_runtime_minutes,
        'instruments': settings.get('instruments.enabled', []),
        'market_close_time': market_close,
        'market_timezone': runtime_cfg.get('market_timezone', 'Asia/Kolkata'),
        'market_session': start_status.to_dict(),
    }, indent=2, ensure_ascii=False))

    started = time.time()
    cycle_no = 0
    stop_reason = ''
    try:
        while True:
            st = market_guard.should_run_cycle()
            if not st.trading_scan_allowed:
                stop_reason = st.reason
                print(json.dumps({
                    'status': 'CONTINUOUS_TRADING_SCANS_STOPPED',
                    'reason': st.reason,
                    'market_session': st.to_dict(),
                    'dashboard_allowed': st.dashboard_allowed,
                    'note': 'Trading scans/execution stopped; dashboard can remain active for analysis.',
                }, indent=2, ensure_ascii=False))
                break

            cycle_no += 1
            print(json.dumps({
                'status': 'CYCLE_STARTED',
                'cycle': cycle_no,
                'timestamp': datetime.now().isoformat(),
                'instruments': settings.get('instruments.enabled', []),
                'note': 'Market scan has started; unified truth mirror writes are queued in background in market-fast mode.',
            }, indent=2, ensure_ascii=False), flush=True)
            result = app.run_cycle(cycle_id=cycle_no)
            payload = _serialize_cycle_result(result)
            print(json.dumps({
                'cycle': cycle_no,
                'timestamp': datetime.now().isoformat(),
                'market_session': st.to_dict(),
                'result': payload,
            }, indent=2, default=str, ensure_ascii=False), flush=True)

            if max_runtime_minutes > 0 and (time.time() - started) >= max_runtime_minutes * 60:
                stop_reason = 'max_runtime_minutes reached'
                print(json.dumps({'status': 'CONTINUOUS_TRADING_SCANS_STOPPED', 'reason': stop_reason, 'dashboard_allowed': True}, indent=2))
                break
            if market_guard.should_stop_after_cycle():
                stop_reason = f'market_close_time {market_close} reached'
                print(json.dumps({'status': 'CONTINUOUS_TRADING_SCANS_STOPPED', 'reason': stop_reason, 'dashboard_allowed': True}, indent=2))
                break
            time.sleep(scan_interval)
    except KeyboardInterrupt:
        print(json.dumps({'status': 'CONTINUOUS_STOPPED', 'reason': 'KeyboardInterrupt / user stopped debug session'}, indent=2))
        try:
            app.logs.shutdown()
        except Exception:
            pass
        return
    finally:
        try:
            app.logs.shutdown()
        except Exception:
            pass

    if dashboard_handle and stop_reason:
        _keep_dashboard_alive_after_trading_stop(settings, market_guard, dashboard_handle, stop_reason)


def _keep_dashboard_alive_after_trading_stop(settings, market_guard, dashboard_handle, reason: str) -> None:
    """Keep the browser dashboard alive after trading scans stop.

    Trading/execution must stop outside market hours, but the user should still be
    able to review logs, Trade Book, rejections, alerts, charts and DB/CSV data in
    the browser while running from VS Code Debug/Run. The dashboard server is
    intentionally started in a background daemon thread, so without this idle loop
    the Python process exits and the dashboard disappears. This function keeps the
    process alive until the user stops debugging or presses Ctrl+C.
    """
    runtime_cfg = settings.get('runtime', {}) or {}
    if not dashboard_handle:
        return
    keep_alive = bool(runtime_cfg.get('keep_dashboard_alive_after_market_close', True))
    if not keep_alive:
        return
    heartbeat_seconds = max(15, int(runtime_cfg.get('dashboard_idle_heartbeat_seconds', 60)))
    url_host = settings.get('dashboard_server.host', '127.0.0.1')
    url_port = settings.get('dashboard_server.port', 8765)
    print(json.dumps({
        'status': 'DASHBOARD_IDLE_AFTER_TRADING_STOP',
        'reason': reason,
        'url': f'http://{url_host}:{url_port}',
        'note': 'Trading scans/execution are stopped. Dashboard remains active for analysis until you stop VS Code debug/run.',
        'market_session': market_guard.status().to_dict(),
    }, indent=2, ensure_ascii=False))
    try:
        while True:
            time.sleep(heartbeat_seconds)
            st = market_guard.status()
            print(json.dumps({
                'status': 'DASHBOARD_STILL_ACTIVE',
                'trading_scan_allowed': st.trading_scan_allowed,
                'dashboard_allowed': st.dashboard_allowed,
                'reason': st.reason,
                'url': f'http://{url_host}:{url_port}',
            }, indent=2, ensure_ascii=False))
    except KeyboardInterrupt:
        print(json.dumps({'status': 'DASHBOARD_IDLE_STOPPED', 'reason': 'KeyboardInterrupt / user stopped debug session'}, indent=2))
    finally:
        try:
            dashboard_handle.shutdown()
            dashboard_handle.server_close()
        except Exception:
            pass


def _serialize_cycle_result(result):
    # Console must stay lightweight during market hours.  Full StrategyDecision
    # payloads can contain hundreds of chart signals/candles and make the next
    # cycle appear stuck while Python prints megabytes of JSON.  Detailed rows
    # still go to dashboard/log files; console gets a compact operational view.
    if isinstance(result, list):
        return [_compact_decision_payload(x) for x in result]
    return _compact_decision_payload(result)


def _compact_decision_payload(x):
    if hasattr(x, '__dataclass_fields__'):
        d = to_flat_dict(x)
    elif isinstance(x, dict):
        d = dict(x)
    else:
        return x
    risk = d.get('risk_snapshot') or {}
    regime = d.get('regime') or {}
    chart = d.get('chart_snapshot') or {}
    return {
        'timestamp': d.get('timestamp'),
        'status': d.get('status'),
        'instrument': d.get('instrument'),
        'selected_strategy': d.get('selected_strategy'),
        'final_score': d.get('final_score'),
        'primary_reject_reason': d.get('primary_reject_reason'),
        'rejection_stage': d.get('rejection_stage'),
        'rejection_severity': d.get('rejection_severity'),
        'human_explanation': d.get('human_explanation'),
        'decision_id': d.get('decision_id'),
        'market_snapshot_id': d.get('market_snapshot_id'),
        'option_chain_snapshot_id': d.get('option_chain_snapshot_id'),
        'data_source': d.get('data_source'),
        'regime': {
            'primary_regime': regime.get('primary_regime'),
            'confidence': regime.get('confidence'),
            'time_segment': regime.get('time_segment'),
        } if isinstance(regime, dict) else regime,
        'chart': {
            'final_direction': chart.get('final_direction'),
            'chart_score': chart.get('chart_score'),
            'approved': chart.get('approved'),
            'skipped': ((chart.get('metadata') or {}).get('skipped') if isinstance(chart.get('metadata'), dict) else None),
        } if isinstance(chart, dict) else chart,
        'risk': {
            'approved': risk.get('approved'),
            'status': risk.get('status'),
            'action': risk.get('action'),
            'capital_available': risk.get('capital_available'),
            'capital_used': risk.get('capital_used'),
        } if isinstance(risk, dict) else risk,
        'reasons': (d.get('reasons') or [])[:8],
    }


def _is_after_time(hhmm: str) -> bool:
    try:
        hh, mm = [int(x) for x in hhmm.split(':')[:2]]
        now = datetime.now().time()
        return now >= dtime(hh, mm)
    except Exception:
        return False

if __name__ == '__main__':
    main()
