from __future__ import annotations
import json
import time
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeoutError
from datetime import datetime
from pathlib import Path
from typing import Any, Dict

from optionedge_ai.config.settings import Settings
from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.broker.zerodha_kite_client import ZerodhaKiteClient
from optionedge_ai.execution.execution_router import ExecutionRouter
from optionedge_ai.execution_intelligence.smart_execution_router import SmartExecutionSafetyError
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard
from optionedge_ai.execution.capital_consistency_guard import CapitalConsistencyGuard
from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline
from optionedge_ai.validation.config_validator import ConfigValidator
from optionedge_ai.alerts.alert_manager import AlertManager
from optionedge_ai.state_store.state_store import JsonStateStore
from optionedge_ai.emergency.kill_switch_engine import KillSwitchEngine
from optionedge_ai.emergency.emergency_squareoff_engine import EmergencySquareOffEngine
from optionedge_ai.manual_control.manual_override_controller import ManualOverrideController, ManualControlResult
from optionedge_ai.recovery.disaster_recovery_manager import DisasterRecoveryManager
from optionedge_ai.recovery.restart_state_reconciler import RestartStateReconciler
from optionedge_ai.position_supervisor.position_limit_enforcer import LivePositionLimitEnforcer
from optionedge_ai.order_supervisor.order_supervisor import OrderSupervisor
from optionedge_ai.logging_store.sqlite_trade_store import SqliteTradeAuditStore
from optionedge_ai.notifications.notification_router import NotificationRouter
from optionedge_ai.notifications.telegram_trade_confirmation import TelegramTradeConfirmationGate
from optionedge_ai.chart_intelligence.chart_event_monitor import ChartIntelligenceEventMonitor
from optionedge_ai.chart_intelligence.chart_event_store import ChartEventSQLiteStore
from optionedge_ai.contracts.models import (
    to_flat_dict, SCHEMA_VERSION, StrategyDecision, RegimeSnapshot,
    ChartIntelligenceSnapshot, PortfolioRiskSnapshot,
)
from optionedge_ai.contracts.enums import DecisionStatus, MarketRegime
from optionedge_ai.external_context import ExternalContextAutoUpdater
from optionedge_ai.runtime.background_jobs import BackgroundJobManager
from optionedge_ai.decision_truth.latency_profiler import slowest_duration_stage, duration_timing_items, DEFAULT_STAGE_ORDER
from optionedge_ai.orchestration.decision_scan_truth import DecisionTruth, ScanHealthTruth, attach_truth
from optionedge_ai.orchestration.scan_deadline_context import ScanDeadlineContext, ScanDeadlineExceeded
from optionedge_ai.orchestration.post_decision_event_bus import AsyncPublisherHub, DecisionLifecycleEvent, PostDecisionEventBus
from optionedge_ai.decisioning.operator_display_normalizer import display_strategy, risk_display_fields
from optionedge_ai.core.decision_envelope import build_decision_health_envelope, apply_decision_health_envelope
from optionedge_ai.runtime import ApiRepairWorker, ExecutorBulkhead
from optionedge_ai.data.instrument_universe import InstrumentUniverseBuilder, InstrumentUniverseStore, UniverseReadinessState
from optionedge_ai.data.subscription_planner import SubscriptionMode, SubscriptionPlanner
from optionedge_ai.data.market_data_ingestion_service import MarketDataIngestionService
from optionedge_ai.state_store import QuoteStateStore
from optionedge_ai.observability import ProfessionalLatencyReportBuilder


from optionedge_ai.position_management import PositionLifecycleTracker, PartialExitEngine, ExitOrderRouter
from optionedge_ai.execution.live_readiness import LiveReadinessChecker
from optionedge_ai.execution.restricted_live_dry_run import RestrictedLiveDryRunReadiness
from optionedge_ai.execution.controlled_live_enablement import ControlledLiveEnablementGate, ManualApprovalRecord
from optionedge_ai.broker.live_reconciliation_manager import LiveBrokerReconciliationManager
from optionedge_ai.live_readiness.live_readiness_checklist import LiveReadinessChecklist
from optionedge_ai.position_management import PreExecutionPositionGate
from optionedge_ai.risk.capital import CapitalConfig, WalletProviderResolver, UnifiedCapitalGate, CapitalAuditLogger, CapitalEventPublisher
from optionedge_ai.pricing.position_price_utils import build_position_price_snapshot
from optionedge_ai.institutional_proof import InstrumentMasterFreshnessGuard, InstitutionalReconciliationGate, StartupPositionReconciliationRepair
from optionedge_ai.data_truth import MarketDataTruthEngine, StaleQuoteKillSwitch
from optionedge_ai.governance import ComplianceGovernanceEngine
from optionedge_ai.self_governance import SelfGovernanceEngine
from optionedge_ai.unified_truth import UnifiedTruthHub, UnifiedTruthReadOnlyAuditEngine, UnifiedTruthHardEnforcer

class AppOrchestrator:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.base_log_path = Path(settings.get("storage.csv.base_path", "data/logs"))
        self.logs = LogRouter(settings.get("storage.type", "CSV"), settings.get("storage.csv.base_path", "data/logs"), settings.get("storage.db.url"), settings=settings)
        self.notifications = NotificationRouter(settings)
        self.alerts = AlertManager(self.notifications)
        self.telegram_confirmation = TelegramTradeConfirmationGate(settings)
        self.chart_event_monitor = ChartIntelligenceEventMonitor(settings)
        self.chart_event_store = ChartEventSQLiteStore(settings.get("storage.db.url", "sqlite:///data/optionedge_ai.db"), settings.get("chart_intelligence.alerts.db_enabled", True))
        # Runtime scan watchdog state.  This is diagnostic/safety plumbing, not a
        # trading fallback: it shows the exact phase where a symbol scan is stuck
        # and prevents the main market loop from waiting indefinitely.
        self._active_symbol_stage: Dict[str, str] = {}
        self._timed_out_symbol_scans: Dict[str, Dict[str, Any]] = {}
        self._symbol_stage_diagnostics: Dict[str, Dict[str, Any]] = {}
        self._symbol_stage_diagnostics_by_decision: Dict[tuple[str, Any, str], Dict[str, Any]] = {}
        self._late_decisions_after_timeout: Dict[str, Dict[str, Any]] = {}
        self.trade_db = SqliteTradeAuditStore(
            settings.get("storage.db.url", "sqlite:///data/optionedge_ai.db"),
            settings.get("storage.db.trade_audit_enabled", True),
        )
        self.activity = {"total_scans": 0, "approved_trades": 0, "executed_trades": 0, "rejected_trades": 0, "no_trade": 0, "nifty_scans": 0, "banknifty_scans": 0, "rejection_counts": {}}
        self._premarket_logged_keys: set[str] = set()
        # Repeated DATA_UNSAFE cycles must block trading but must not spam Telegram/console.
        self._data_unsafe_alert_last_sent: Dict[str, float] = {}
        self._post_decision_executor = ExecutorBulkhead(
            name="post_decision",
            max_workers=int(settings.get("post_decision_side_effects.max_workers", 1) or 1),
            max_inflight=int(settings.get("post_decision_side_effects.max_inflight", 64) or 64),
            thread_name_prefix="PostDecisionWriter",
        )
        self._api_repair_executor = ExecutorBulkhead(
            name="api_repair",
            max_workers=int(settings.get("api_repair.worker_threads", 1) or 1),
            max_inflight=int(settings.get("api_repair.max_inflight", 16) or 16),
            thread_name_prefix="ApiRepairWorker",
        )
        self._post_decision_event_bus = PostDecisionEventBus(
            handler=self._handle_post_decision_lifecycle_event,
            max_queue_size=int(settings.get("post_decision_event_bus.max_queue_size", 1000) or 1000),
            enqueue_timeout_ms=int(settings.get("post_decision_event_bus.enqueue_timeout_ms", 5) or 5),
            worker_name="PostDecisionEventBus",
            auto_start=bool(settings.get("post_decision_event_bus.enabled", True)),
        )
        self._async_publisher_hub = self._build_async_publisher_hub()
        self._position_snapshot_cache: Dict[str, Any] = {"status": "UNKNOWN", "positions": [], "updated_at": "", "fresh": False}
        self._position_refresh_inflight = False

        report = ConfigValidator().validate(settings)
        self.logs.log("config_validation", {"approved": report.approved, "fatal": report.fatal_messages(), "warnings": report.warning_messages()})
        if not report.approved:
            for msg in report.fatal_messages():
                self.logs.log("alerts", self.alerts.emit("FATAL", "CONFIG", msg).__dict__)
            raise ValueError("Configuration validation failed: " + "; ".join(report.fatal_messages()))
        for msg in report.warning_messages():
            self.logs.log("alerts", self.alerts.emit("WARN", "CONFIG", msg).__dict__)

        self.state_store = JsonStateStore(settings.get("state_store.runtime_state_path", "data/state/runtime_state.json"))
        self.kill_switch = KillSwitchEngine(self.state_store)
        self.manual = ManualOverrideController(
            settings.get("manual_control.command_path", "data/control/manual_command.json"),
            settings.get("manual_control.audit_path", "data/control/manual_command_history.jsonl"),
        )

        self.broker = ZerodhaKiteClient(
            settings.get("broker.api_key", ""),
            settings.get("broker.access_token", ""),
            settings.get("execution.allow_real_orders", False),
            settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"),
            settings.get("broker.instrument_exchange", "NFO"),
            settings.get("broker.refresh_instruments_on_start", False),
            settings.get("execution.dry_run_live_orders", False),
            settings.get("execution.live_fill_timeout_seconds", 8),
            settings.get("execution.live_poll_interval_seconds", 0.5),
            settings.get("broker.api_timeout_seconds", 2.0),
            settings,
        )
        self.position_supervisor = LivePositionLimitEnforcer(self.broker, settings)
        self.order_supervisor = OrderSupervisor(self.broker, settings.get("order_supervisor.max_open_age_seconds", 30))
        self.squareoff = EmergencySquareOffEngine(self.broker, settings.get("execution.dry_run_live_orders", True), settings.get("instruments.product", "MIS"))
        self.recovery = DisasterRecoveryManager(self.broker, self.state_store, self.kill_switch, settings)
        self.restart_reconciler = RestartStateReconciler(self.broker, self.state_store)

        self.pipeline = DecisionPipeline(settings, self.broker)
        self._setup_quote_state_runtime()
        self._setup_instrument_universe_runtime()
        self._setup_candle_mtf_feature_runtime()
        self.exec_router = ExecutionRouter(self.broker, settings)
        self.position_tracker = PositionLifecycleTracker(settings)
        self.partial_exit_engine = PartialExitEngine(settings)
        self.exit_order_router = ExitOrderRouter(self.broker, settings)
        self.live_readiness_checker = LiveReadinessChecker(settings)
        self.restricted_live_dry_run = RestrictedLiveDryRunReadiness(settings)
        self.controlled_live_gate = ControlledLiveEnablementGate(settings)
        self.live_reconciliation_manager = LiveBrokerReconciliationManager(self.broker, settings)
        self.api_repair_worker = self._build_api_repair_worker()
        self.live_readiness_checklist = LiveReadinessChecklist(settings)
        self.pre_execution_position_gate = PreExecutionPositionGate(settings)
        self.capital_config = CapitalConfig.from_settings(settings)
        self.capital_wallet_resolver = WalletProviderResolver(self.capital_config, self.broker, self.position_tracker)
        self.capital_audit_logger = CapitalAuditLogger(self.capital_config)
        self.unified_capital_gate = UnifiedCapitalGate(self.capital_wallet_resolver, self.capital_config, self.capital_audit_logger)
        self.lot_size_guard = DynamicLotSizeGuard(settings)
        self.capital_consistency_guard = CapitalConsistencyGuard()
        self.instrument_freshness_guard = InstrumentMasterFreshnessGuard(settings)
        self.reconciliation_hard_gate = InstitutionalReconciliationGate(self.broker, settings)
        self.startup_position_repair = StartupPositionReconciliationRepair(settings, self.position_tracker, self.broker, self.state_store)
        self.data_truth_engine = MarketDataTruthEngine(settings)
        self.data_truth_kill_switch = StaleQuoteKillSwitch(settings)
        self.governance_engine = ComplianceGovernanceEngine(settings)
        self.self_governance_engine = SelfGovernanceEngine(settings)
        self.unified_truth_hub = UnifiedTruthHub(settings)
        self.unified_truth_hard_enforcer = UnifiedTruthHardEnforcer(settings, self.unified_truth_hub)
        self.unified_truth_read_only_audit = UnifiedTruthReadOnlyAuditEngine(settings, Path(__file__).resolve().parents[2])
        self.background_jobs = BackgroundJobManager(settings, self.logs, Path(__file__).resolve().parents[2])
        self.capital_event_publisher = CapitalEventPublisher()
        self.external_context_updater = ExternalContextAutoUpdater(settings)
        # Startup/test Telegram diagnostics are intentionally disabled in production alert intelligence.
        self._emit_startup_telegram_diagnostic()
        # Heavy architecture/static audits are not part of the trading startup critical path.
        # They are either explicitly forced via run_on_start or scheduled as daemon background jobs.
        if bool(self.settings.get("unified_truth.audit.run_on_start", False)):
            self._run_unified_truth_read_only_audit()
        self._start_background_jobs()
        self._ensure_instrument_master_fresh_on_start()
        self._repair_stale_positions_on_start()
        if bool(settings.get("recovery.run_boot_check", True)):
            self.logs.log("recovery", self.restart_reconciler.reconcile())
            self.logs.log("recovery", self.recovery.boot_check())



    def _setup_quote_state_runtime(self) -> None:
        """Attach the Phase-2 WebSocket-first QuoteStateStore runtime.

        This method must run before instrument-universe setup so every runtime
        component shares the same QuoteStateStore instance.  It performs no Kite
        REST quote calls and starts no background feed by itself; real WebSocket
        ticks are published through MarketDataIngestionService/KiteWebSocketFeed
        when the live feed is configured by the runtime.
        """
        try:
            store = getattr(self.pipeline, "quote_state_store", None)
            if store is None:
                store = QuoteStateStore(
                    freshness_limit_ms=float(
                        self.settings.get(
                            "quote_state.freshness_limit_ms",
                            self.settings.get("data_quality.max_quote_age_ms", 7000.0),
                        ) or 7000.0
                    )
                )
                self.pipeline.quote_state_store = store
            if hasattr(store, "attach_repair_scheduler") and hasattr(self.pipeline, "api_repair_scheduler"):
                store.attach_repair_scheduler(self.pipeline.api_repair_scheduler)
            self.quote_state_store = store
            if not hasattr(self.pipeline, "option_chain_state_store") or self.pipeline.option_chain_state_store is None:
                from optionedge_ai.state_store import OptionChainStateStore
                self.pipeline.option_chain_state_store = OptionChainStateStore(
                    freshness_limit_ms=float(self.settings.get("option_chain_state.freshness_limit_ms", self.settings.get("data_quality.max_quote_age_ms", 7000.0)) or 7000.0)
                )
            self.option_chain_state_store = self.pipeline.option_chain_state_store
            if hasattr(self.option_chain_state_store, "bind_to_quote_store"):
                self.option_chain_state_store.bind_to_quote_store(store)
            self.market_data_ingestion_service = MarketDataIngestionService(store)
            self.logs.log("quote_state", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "QUOTE_STATE_RUNTIME_ATTACHED",
                "source_contract": "WEBSOCKET_FIRST_MEMORY_STORE",
                "current_decision_allowed_sources": sorted(getattr(store, "current_decision_sources", [])),
                "scan_time_kite_quote_calls": 0,
                "current_decision_waited_for_quote_repair": False,
                "option_chain_truth_source": "OptionChainStateStore",
                "raw_option_rows_build_calls_in_scan": 0,
            })
        except Exception as exc:
            self.logs.log("quote_state", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "QUOTE_STATE_RUNTIME_ATTACH_FAILED",
                "reason": repr(exc),
                "scan_time_kite_quote_calls": 0,
                "current_decision_waited_for_quote_repair": False,
            })
            raise


    def _setup_candle_mtf_feature_runtime(self) -> None:
        """Expose Phase-4 Candle/MTF/Feature state health for system/dashboard reports.

        The stores are owned by DecisionPipeline and fed by QuoteStateStore
        subscribers. This setup method performs no candle-history fetch, no file
        write in the decision path, and no synchronous repair wait.
        """
        try:
            self.candle_state_builder = getattr(self.pipeline, "candle_state_builder", None)
            self.mtf_state_store = getattr(self.pipeline, "mtf_state_store", None)
            self.feature_state_store = getattr(self.pipeline, "feature_state_store", None)
            mtf_metrics = self.mtf_state_store.metrics() if hasattr(self.mtf_state_store, "metrics") else {}
            feature_metrics = self.feature_state_store.metrics() if hasattr(self.feature_state_store, "metrics") else {}
            candle_metrics = self.candle_state_builder.metrics() if hasattr(self.candle_state_builder, "metrics") else {}
            self.logs.log("mtf_state", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "CANDLE_MTF_FEATURE_RUNTIME_ATTACHED",
                "candle_truth_source": "CandleStateBuilder.incremental_quote_events",
                "mtf_truth_source": "MTFStateStore.memory_read",
                "feature_truth_source": "FeatureStateStore.memory_read",
                "scan_time_historical_calls": 0,
                "candle_metrics": candle_metrics,
                "mtf_metrics": mtf_metrics,
                "feature_metrics": feature_metrics,
            })
        except Exception as exc:
            self.logs.log("mtf_state", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "CANDLE_MTF_FEATURE_RUNTIME_ATTACH_FAILED",
                "reason": repr(exc),
                "scan_time_historical_calls": 0,
            })
            raise


    def _setup_instrument_universe_runtime(self) -> None:
        """Attach the Phase-1 prebuilt universe/subscription lifecycle runtime.

        The decision pipeline is only allowed to read the published snapshot
        version.  Building/publishing happens in warm runtime hooks before the
        symbol decision path starts, and never inside DecisionPipeline.run_once().
        """
        try:
            master = getattr(self.broker, "instrument_master", None)
            if master is None:
                from optionedge_ai.broker.instrument_master import KiteInstrumentMaster
                master = KiteInstrumentMaster(self.settings.get("broker.instrument_cache_path", "data/instruments/kite_instruments.csv"))
                master.load_from_cache()
            self.instrument_universe_store = InstrumentUniverseStore()
            self.instrument_universe_builder = InstrumentUniverseBuilder(
                master,
                exchange=self.settings.get("broker.instrument_exchange", "NFO"),
                default_strike_window=int(self.settings.get("instrument_universe.default_strike_window", self.settings.get("option_chain.strike_window", 8)) or 8),
            )
            far_mode_raw = str(self.settings.get("instrument_universe.far_token_mode", "QUOTE") or "QUOTE").upper()
            far_mode = SubscriptionMode.LTP if far_mode_raw == "LTP" else SubscriptionMode.QUOTE
            self.subscription_planner = SubscriptionPlanner(
                max_total_tokens=int(self.settings.get("instrument_universe.max_total_tokens", 3000) or 3000),
                max_full_depth_tokens=int(self.settings.get("instrument_universe.max_full_depth_tokens", 200) or 200),
                max_full_depth_atm_distance=int(self.settings.get("instrument_universe.max_full_depth_atm_distance", 8) or 8),
                far_token_mode=far_mode,
            )
            # Expose read-only/runtime contracts to the pipeline without letting
            # it build/resolve the universe in the hot path.
            self.pipeline.instrument_universe_store = self.instrument_universe_store
            self.pipeline.subscription_planner = self.subscription_planner
            if hasattr(self.pipeline, "dedicated_snapshot_state_provider"):
                self.pipeline.dedicated_snapshot_state_provider.instrument_universe_store = self.instrument_universe_store
            if hasattr(self.pipeline, "option_chain_state_store") and hasattr(self.pipeline.option_chain_state_store, "bind_to_quote_store"):
                self.pipeline.option_chain_state_store.bind_to_quote_store(getattr(self.pipeline, "quote_state_store", None))
            if hasattr(self.pipeline, "warm_state_preparation_worker"):
                self.pipeline.warm_state_preparation_worker.pre_state_publish_hook = self._prepare_instrument_universe_from_bundle
            self.logs.log("instrument_universe", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "INSTRUMENT_UNIVERSE_RUNTIME_ATTACHED",
                "hot_path_contract": "DECISION_READS_PUBLISHED_UNIVERSE_VERSION_ONLY",
                "scan_time_instrument_resolve_calls": 0,
            })
        except Exception as exc:
            self.logs.log("instrument_universe", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "INSTRUMENT_UNIVERSE_RUNTIME_ATTACH_FAILED",
                "reason": repr(exc),
                "scan_time_instrument_resolve_calls": 0,
            })

    def _selected_symbols_from_bundle(self, bundle: Any) -> list[str]:
        selected: list[str] = []
        for row in list(getattr(bundle, "option_rows", []) or []):
            role = str(row.get("selection_role") or row.get("row_role") or "").upper()
            if role not in {"SELECTED", "ATM", "CANDIDATE"}:
                continue
            for key in ("ce_tradingsymbol", "pe_tradingsymbol", "tradingsymbol"):
                value = str(row.get(key) or "").strip().upper()
                if value:
                    selected.append(value)
        return list(dict.fromkeys(selected))

    def _prepare_instrument_universe_from_bundle(self, *, symbol: str, bundle: Any, cycle_id: str = "", decision_id: str = "") -> Dict[str, Any]:
        """Warm-path instrument universe publication from already available spot.

        This does not call Kite quote/REST or historical APIs.  It uses the local
        broker instrument master and the spot already present in the warm bundle
        to build/publish a universe snapshot and subscription plan before the
        decision path reads prepared state.
        """
        started = time.perf_counter()
        if not hasattr(self, "instrument_universe_store") or not hasattr(self, "instrument_universe_builder"):
            return {
                "status": "INSTRUMENT_UNIVERSE_RUNTIME_NOT_ATTACHED",
                "reason_codes": ["INSTRUMENT_UNIVERSE_RUNTIME_NOT_ATTACHED"],
                "scan_time_instrument_resolve_calls": 0,
                "trade_hot_path": False,
            }
        market = getattr(bundle, "market", None)
        spot_price = getattr(market, "spot_price", None)
        selected_symbols = self._selected_symbols_from_bundle(bundle)
        normalized_symbol = str(symbol or "").upper()
        previous_snapshot = self.instrument_universe_store.read(normalized_symbol)
        transition_event = self._instrument_universe_transition_event(
            previous_snapshot=previous_snapshot,
            spot_price=spot_price,
            selected_symbols=selected_symbols,
            bundle=bundle,
        )
        if transition_event:
            self.instrument_universe_store.mark(
                normalized_symbol,
                UniverseReadinessState.WARMING,
                f"{transition_event}:PREBUILD_PROMOTION_PENDING",
            )
        try:
            snapshot = self.instrument_universe_builder.build(
                symbol,
                spot_price=spot_price,
                selected_tradingsymbols=selected_symbols,
            )
            plan = self.subscription_planner.build_from_universe(snapshot, selected_tradingsymbols=selected_symbols)
            # Preserve immutability by publishing a replaced copy with the latest
            # subscription-health status attached.  If a rollover/ATM rotation/
            # selected-leg change was detected, the transient WARMING state is
            # promoted only after a complete prebuilt universe and subscription
            # plan have been generated.
            from dataclasses import replace
            promoted_readiness = snapshot.readiness_state
            if transition_event and snapshot.readiness_state == UniverseReadinessState.UNIVERSE_READY.value and plan.readiness_state == "READY":
                promoted_readiness = UniverseReadinessState.UNIVERSE_READY.value
            published = self.instrument_universe_store.publish(replace(snapshot, readiness_state=promoted_readiness, subscription_health_status=plan.readiness_state))
            pipeline = getattr(self, "pipeline", None)
            if pipeline is not None and hasattr(getattr(pipeline, "option_chain_state_store", None), "register_universe"):
                pipeline.option_chain_state_store.register_universe(
                    published,
                    selected_tradingsymbols=selected_symbols,
                    quote_store=getattr(pipeline, "quote_state_store", None),
                    bootstrap_existing_quotes=False,
                )
            payload = published.to_dict()
            result = {
                "status": "INSTRUMENT_UNIVERSE_PUBLISHED",
                "symbol": str(symbol or "").upper(),
                "cycle_id": cycle_id,
                "decision_id": decision_id,
                "readiness_state": payload.get("readiness_state"),
                "reason_codes": payload.get("reason_codes", []),
                "universe_snapshot_version": payload.get("universe_snapshot_version") or payload.get("snapshot_version"),
                "subscription_plan_version": payload.get("subscription_plan_version"),
                "subscription_health_status": plan.readiness_state,
                "transition_event": transition_event or "NONE",
                "previous_universe_snapshot_version": getattr(previous_snapshot, "snapshot_version", "") if previous_snapshot is not None else "",
                "readiness_transition": "WARMING_TO_UNIVERSE_READY" if transition_event and payload.get("readiness_state") == UniverseReadinessState.UNIVERSE_READY.value else "NO_TRANSITION",
                "full_depth_tokens": len(plan.full_tokens),
                "quote_tokens": len(plan.quote_tokens),
                "ltp_tokens": len(plan.ltp_tokens),
                "rejected_tokens": len(plan.rejected_tokens),
                "scan_time_instrument_resolve_calls": 0,
                "universe_build_ms": payload.get("universe_build_ms", 0.0),
                "atm_rotation_ms": payload.get("atm_rotation_ms", 0.0),
                "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "trade_hot_path": False,
            }
            self.logs.log("instrument_universe", result)
            return result
        except Exception as exc:
            snapshot = self.instrument_universe_store.mark(symbol, UniverseReadinessState.HALTED, f"INSTRUMENT_UNIVERSE_PREPARE_ERROR:{exc!r}")
            result = {
                "status": "INSTRUMENT_UNIVERSE_PREPARE_FAILED",
                "symbol": str(symbol or "").upper(),
                "cycle_id": cycle_id,
                "decision_id": decision_id,
                "reason": repr(exc),
                "readiness_state": snapshot.readiness_state,
                "reason_codes": list(snapshot.reason_codes),
                "scan_time_instrument_resolve_calls": 0,
                "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "trade_hot_path": False,
            }
            self.logs.log("instrument_universe", result)
            return result



    def _instrument_universe_transition_event(self, *, previous_snapshot: Any, spot_price: Any, selected_symbols: list[str], bundle: Any) -> str:
        """Return the readiness transition trigger before rebuilding universe state.

        Phase-1 DOCX requires expiry rollover, ATM shift, reconnect, and selected-leg
        changes to move through WARMING/DEGRADED before promotion.  This helper is
        warm-path only; it does not resolve instruments or call broker APIs.
        """
        if previous_snapshot is None:
            return "INITIAL_UNIVERSE_BUILD"
        metadata = dict(getattr(getattr(bundle, "market", None), "metadata", {}) or {})
        if bool(metadata.get("websocket_reconnected") or metadata.get("feed_reconnected") or metadata.get("reconnect_detected")):
            return "WEBSOCKET_RECONNECT"
        previous_expiry = str(getattr(previous_snapshot, "selected_expiry", "") or "")
        requested_expiry = str(metadata.get("selected_expiry") or metadata.get("expiry") or getattr(bundle, "expiry", "") or "")
        if requested_expiry and previous_expiry and requested_expiry != previous_expiry:
            return "EXPIRY_ROLLOVER"
        previous_atm = getattr(previous_snapshot, "selected_atm", None)
        strike_range = list(getattr(previous_snapshot, "strike_range", ()) or [])
        if previous_atm is not None and spot_price is not None and strike_range:
            try:
                new_atm = min((float(x) for x in strike_range), key=lambda strike: abs(strike - float(spot_price)))
                if float(new_atm) != float(previous_atm):
                    return "ATM_SHIFT"
            except Exception:
                return "ATM_RECALCULATION_REQUIRED"
        previous_selected = {
            str(getattr(contract, "tradingsymbol", "") or "").upper()
            for contract in list(getattr(previous_snapshot, "contracts", ()) or [])
            if bool(getattr(contract, "selected_leg", False) or getattr(contract, "required", False))
        }
        current_selected = {str(s or "").upper() for s in selected_symbols if str(s or "").strip()}
        if current_selected and previous_selected and current_selected != previous_selected:
            return "SELECTED_LEG_CHANGE"
        return ""

    def _start_background_jobs(self) -> None:
        """Start non-blocking health/audit workers after core objects are available.

        Background workers are daemon threads with delayed first run; they must
        never delay broker setup, dashboard startup, instrument freshness, or
        PAPER/LIVE decision flow.
        """
        try:
            self.background_jobs.start()
        except Exception as exc:
            self.logs.log("background_jobs_status", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "BACKGROUND_JOBS_START_ERROR_NON_BLOCKING",
                "reason": repr(exc),
                "action": "IGNORE_FOR_TRADING_FLOW",
            })

    def _build_api_repair_worker(self) -> ApiRepairWorker:
        worker = ApiRepairWorker(self.pipeline.api_repair_scheduler)
        for repair_kind in ("SELECTED_LEG_QUOTE_DEPTH_REPAIR", "OPTION_CHAIN_COVERAGE_REPAIR", "HISTORICAL_MTF_REPAIR"):
            worker.register_handler(repair_kind, self._handle_market_state_repair_request)
        worker.register_handler("BROKER_ORDER_POSITION_SYNC", self._handle_broker_truth_repair_request)
        worker.register_handler("DASHBOARD_REPORT_REFRESH", self._handle_dashboard_report_repair_request)
        # Phase 6 confidence-hardening: repair output may only become state truth
        # through explicitly registered writer/ack paths.  Market-state repairs are
        # executed via DecisionPipeline.prepare_warm_state, which already uses the
        # approved Quote/OptionChain/Candle/MTF/Feature store writers; these writer
        # callbacks only validate and account that approved path.
        for domain in ("QUOTE_DEPTH", "OPTION_CHAIN", "MTF_BACKFILL"):
            worker.register_state_writer(domain, self._ack_market_state_repair_writer)
        worker.register_state_writer("BROKER_TRUTH", self._ack_broker_truth_repair_writer)
        return worker

    def _build_async_publisher_hub(self) -> AsyncPublisherHub:
        return AsyncPublisherHub(
            handlers={
                "dashboard": lambda payload: self.logs.log("dashboard_events", dict(payload)),
                "report": lambda payload: self.logs.log("report_events", dict(payload)),
                "replay": lambda payload: self.logs.log("replay_events", dict(payload)),
                "audit": lambda payload: self.logs.log("decision_audit", dict(payload)),
                "alert": self._publish_alert_payload,
            },
            auto_start=bool(self.settings.get("async_publisher_hub.enabled", True)),
        )

    def _executor_bulkhead_metrics(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"executor_bulkheads_schema_version": "executor_bulkheads.v1"}
        for name in ("_post_decision_executor", "_api_repair_executor"):
            executor = getattr(self, name, None)
            metrics = getattr(executor, "metrics", None)
            if callable(metrics):
                try:
                    out.update(metrics())
                except Exception as exc:
                    out[f"{name}_metrics_error"] = repr(exc)
        return out

    def _publish_alert_payload(self, payload: Dict[str, Any]) -> None:
        alert_record = self.alerts.emit(
            payload.get("severity", "WARNING"),
            payload.get("category", "POST_DECISION"),
            payload.get("message", "Post-decision update"),
            decision_id=payload.get("decision_id"),
            snapshot_id=payload.get("snapshot_id"),
            metadata=payload.get("metadata", {}),
        )
        self.logs.log("alerts", alert_record.__dict__)

    def _handle_market_state_repair_request(self, request) -> Dict[str, Any]:
        payload = dict(getattr(request, "payload", {}) or {})
        symbol = str(payload.get("symbol") or "UNKNOWN").upper()
        result = self.pipeline.prepare_warm_state(symbol, cycle_id=str(payload.get("cycle") or getattr(self, "_current_cycle_id", "") or ""))
        out = result.to_dict()
        out["repair_kind"] = getattr(request, "repair_kind", "")
        out["repair_domain"] = getattr(request, "domain", "")
        out["trade_hot_path"] = False
        out["current_decision_waits_for_repair"] = False
        out["requires_state_store_write"] = True
        out["approved_state_writer_path"] = "DecisionPipeline.prepare_warm_state"
        out["state_store_write_count"] = 1 if str(out.get("status", "")).upper() in {"WARM_STATE_READY", "READY", "OK"} else 0
        return out

    def _handle_broker_truth_repair_request(self, request) -> Dict[str, Any]:
        try:
            positions = self.position_tracker.load_open_positions()
        except Exception:
            positions = []
        result = self.live_reconciliation_manager.reconcile_positions(positions)
        payload = result.__dict__ if hasattr(result, "__dict__") else {"result": result}
        return {
            "status": "BROKER_TRUTH_SYNC_REPAIRED" if str(payload.get("status", "")).upper() == "SYNCED" else "BROKER_TRUTH_SYNC_REQUIRES_ATTENTION",
            "repair_kind": getattr(request, "repair_kind", ""),
            "repair_domain": getattr(request, "domain", ""),
            "trade_hot_path": False,
            "current_decision_waits_for_repair": False,
            "broker_truth": payload,
        }

    def _handle_dashboard_report_repair_request(self, request) -> Dict[str, Any]:
        return {
            "status": "DASHBOARD_REPORT_REFRESH_DEFERRED_TO_COLD_PATH",
            "repair_kind": getattr(request, "repair_kind", ""),
            "repair_domain": getattr(request, "domain", ""),
            "trade_hot_path": False,
            "current_decision_waits_for_repair": False,
        }

    def _ack_market_state_repair_writer(self, request, payload) -> int:
        """Validate market-state repair was routed through the approved store writer path."""
        path = str((payload or {}).get("approved_state_writer_path") or "")
        if path != "DecisionPipeline.prepare_warm_state":
            return 0
        return max(0, int((payload or {}).get("state_store_write_count", 0) or 0))

    def _ack_broker_truth_repair_writer(self, request, payload) -> int:
        """Phase-7-compatible broker truth writer acknowledgement.

        Phase 6 owns scheduling/no-wait/circuit safety. Full BrokerTruthStore and
        order-lifecycle mutation is Phase 7 scope, so this writer deliberately
        reports zero unless a future Phase-7 handler adds an explicit approved
        state_store_write_count.
        """
        return max(0, int((payload or {}).get("state_store_write_count", 0) or 0))

    def _enqueue_api_repair_processing(self, cycle_id: int | str | None) -> None:
        if not bool(self.settings.get("api_repair.process_after_cycle", True)):
            return
        try:
            self._api_repair_executor.submit(self._process_api_repairs_after_cycle, cycle_id)
            last_result = getattr(self._api_repair_executor, "last_submit_result", lambda: None)()
            if last_result is not None and not getattr(last_result, "accepted", True):
                self.logs.log("api_repair_worker", {
                    "timestamp": datetime.now().isoformat(),
                    "cycle": cycle_id,
                    "status": "API_REPAIR_WORKER_ENQUEUE_REJECTED_BY_BULKHEAD",
                    "bulkhead": last_result.to_dict() if hasattr(last_result, "to_dict") else str(last_result),
                    "trade_hot_path": False,
                    "current_decision_waits_for_repair": False,
                })
        except Exception as exc:
            self.logs.log("api_repair_worker", {
                "timestamp": datetime.now().isoformat(),
                "cycle": cycle_id,
                "status": "API_REPAIR_WORKER_ENQUEUE_FAILED",
                "reason": repr(exc),
                "trade_hot_path": False,
                "current_decision_waits_for_repair": False,
            })

    def _process_api_repairs_after_cycle(self, cycle_id: int | str | None) -> None:
        started = time.perf_counter()
        try:
            batches = self.api_repair_worker.drain_batches(
                max_batches=int(self.settings.get("api_repair.max_batches_per_drain", 5) or 5),
                max_batch_size=int(self.settings.get("api_repair.max_batch_size", 25) or 25),
            )
            results = [item for batch in batches for item in batch]
            summary = {
                "timestamp": datetime.now().isoformat(),
                "cycle": cycle_id,
                "status": "API_REPAIR_WORKER_DRAIN_COMPLETED",
                "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 3),
                "processed": len(results),
                "batch_count": len(batches),
                "batch_sizes": [len(batch) for batch in batches],
                "results": [r.to_dict() for r in results],
                "scheduler_metrics": self.pipeline.api_repair_scheduler.metrics(),
                "worker_metrics": self.api_repair_worker.metrics(),
                "trade_hot_path": False,
                "current_decision_waits_for_repair": False,
            }
            self.logs.log("api_repair_worker", summary)
        except Exception as exc:
            self.logs.log("api_repair_worker", {
                "timestamp": datetime.now().isoformat(),
                "cycle": cycle_id,
                "status": "API_REPAIR_WORKER_DRAIN_ERROR",
                "reason": repr(exc),
                "trade_hot_path": False,
                "current_decision_waits_for_repair": False,
            })

    def _run_unified_truth_read_only_audit(self) -> None:
        """Identify private/duplicate data producers without changing flow.

        This static source-code audit is heavy and writes many audit rows. It must
        not run on every normal trading/dashboard startup. Enable it explicitly
        with unified_truth.audit.run_on_start: true when doing architecture audit.
        """
        if not bool(self.settings.get("unified_truth.audit.run_on_start", False)):
            self.logs.log("unified_truth_audit_status", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "SKIPPED_ON_START",
                "reason": "Static read-only audit disabled for normal startup; set unified_truth.audit.run_on_start=true to run it.",
                "read_only": True,
                "action": "SKIP_TO_KEEP_STARTUP_RESPONSIVE",
            })
            return
        try:
            summary = self.unified_truth_read_only_audit.publish(self.logs)
            self.logs.log("unified_truth_audit_status", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": summary.status,
                "findings": summary.findings,
                "high_findings": summary.high_findings,
                "medium_findings": summary.medium_findings,
                "low_findings": summary.low_findings,
                "action": summary.action,
                "reason": summary.reason,
                "read_only": True,
            })
        except Exception as exc:
            self.logs.log("unified_truth_audit_status", {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "status": "AUDIT_ERROR_NON_BLOCKING",
                "reason": repr(exc),
                "read_only": True,
                "action": "IGNORE_FOR_TRADING_FLOW",
            })

    def _repair_stale_positions_on_start(self) -> None:
        """Repair expired local positions before boot checks and broker gates.

        This prevents old PAPER option positions from being interpreted as LIVE
        broker desync on the next morning, while still fail-closing when a LIVE
        expired symbol is actually present at the broker.
        """
        try:
            result = self.startup_position_repair.repair()
            payload = result.to_dict()
            self.logs.log("position_reconciliation_repair", payload)
            if result.repaired_count:
                self.logs.log("alerts", self.alerts.emit("INFO", "POSITION_RECONCILIATION_REPAIR", result.reason, metadata=payload).__dict__)
                # If a previous automatic broker-desync pause was caused only by
                # stale expired state, allow scans again after successful repair.
                if result.approved and bool(self.settings.get("broker_reconciliation.auto_resume_after_safe_repair", True)):
                    state = self.state_store.load()
                    if not state.kill_switch_active and not state.trading_enabled:
                        self.logs.log("kill_switch", self.kill_switch.resume_trading("EXPIRED_POSITION_REPAIR_COMPLETED", source="RECONCILIATION_REPAIR"))
            if not result.approved:
                self.logs.log("alerts", self.alerts.emit("FATAL", "POSITION_RECONCILIATION_REPAIR_REQUIRED", result.reason, metadata=payload).__dict__)
                self.kill_switch.pause_trading("POSITION_RECONCILIATION_REPAIR_REQUIRED", source="RECONCILIATION_REPAIR")
        except Exception as exc:
            self.logs.log("position_reconciliation_repair", {"timestamp": datetime.now().isoformat(), "approved": False, "status": "ERROR", "reason": repr(exc)})
            if bool(self.settings.get("broker_reconciliation.block_on_repair_error", True)):
                self.kill_switch.pause_trading("POSITION_RECONCILIATION_REPAIR_ERROR", source="RECONCILIATION_REPAIR")

    def _ensure_instrument_master_fresh_on_start(self) -> None:
        """Daily startup refresh for broker instrument master / dynamic lot sizes."""
        try:
            result = self.instrument_freshness_guard.ensure_fresh(self.broker)
            self.logs.log("instrument_master_freshness", result.to_dict())
            if not result.approved:
                self.logs.log("alerts", self.alerts.emit("FATAL", "INSTRUMENT_MASTER_STALE", result.reason, metadata=result.to_dict()).__dict__)
                if bool(self.settings.get("broker.block_trading_when_instrument_master_stale", True)):
                    self.kill_switch.pause_trading("INSTRUMENT_MASTER_STALE_DYNAMIC_LOT_SIZE_UNSAFE", source="INSTRUMENT_MASTER_FRESHNESS")
        except Exception as exc:
            self.logs.log("instrument_master_freshness", {"timestamp": datetime.now().isoformat(), "approved": False, "status": "ERROR", "reason": repr(exc)})
            if bool(self.settings.get("broker.block_trading_when_instrument_master_stale", True)):
                self.kill_switch.pause_trading("INSTRUMENT_MASTER_FRESHNESS_CHECK_FAILED", source="INSTRUMENT_MASTER_FRESHNESS")


    def _is_data_unsafe_fast_fail_decision(self, decision) -> bool:
        try:
            intel = getattr(decision, "decision_intelligence", {}) or {}
            if bool(intel.get("fast_fail_data_unsafe")):
                return True
            stage = str(getattr(decision, "rejection_stage", "") or "")
            reason = str(getattr(decision, "primary_reject_reason", "") or "")
            return stage == "PRE_STRATEGY_DECISION_TRUTH" and "DATA_UNSAFE" in reason
        except Exception:
            return False

    def _log_data_unsafe_fast_fail_decision(self, decision, ids) -> None:
        """Queue DATA_UNSAFE observability without blocking scanner hot path.

        Phase 4 rule: the decision is already created.  This function must not
        synchronously write all logs/alerts/dashboard records before returning.
        """
        reason = str(getattr(decision, "primary_reject_reason", "DATA_UNSAFE") or "DATA_UNSAFE")
        instrument = str(getattr(decision, "instrument", "") or "UNKNOWN")
        recovery_action = self._data_unsafe_recovery_action(reason)
        summary = self._decision_summary_record(decision)
        summary["recovery_action"] = recovery_action
        normalized_reason = self._normalize_data_unsafe_reason(reason)
        base_record = {
            **ids,
            "timestamp": getattr(getattr(decision, "timestamp", None), "isoformat", lambda: datetime.now().isoformat())(),
            "instrument": instrument,
            "status": "BLOCKED",
            "approved": False,
            "reason": reason,
            "rejection_stage": getattr(decision, "rejection_stage", "PRE_STRATEGY_DECISION_TRUTH"),
            "fast_fail_data_unsafe": True,
            "recovery_action": recovery_action,
            "next_action": "Skip heavy analysis now; retry fresh Kite snapshot on next scheduled cycle.",
        }
        alert_hint = {
            "severity": "WARNING",
            "category": "TRADE_DECISION_NO_TRADE",
            "message": f"No trade: {instrument}. Strategy: {getattr(decision, 'selected_strategy', None) or 'Blocked before strategy selection'}. Reason: {reason}",
            "decision_id": getattr(decision, "decision_id", None),
            "snapshot_id": getattr(decision, "market_snapshot_id", None),
            "metadata": {
                "instrument": instrument,
                "selected_strategy": getattr(decision, "selected_strategy", None) or "Blocked before strategy selection",
                "rejection_stage": getattr(decision, "rejection_stage", "PRE_STRATEGY_DECISION_TRUTH"),
                "primary_reject_reason": reason,
                "normalized_reason": normalized_reason,
                "human_explanation": getattr(decision, "human_explanation", "Data unsafe; heavy analysis skipped."),
                "fast_fail_data_unsafe": True,
                "recovery_action": recovery_action,
                "cooldown_seconds": int(self.settings.get("data.data_unsafe_alert_cooldown_seconds", 300) or 300),
            },
        }
        self._enqueue_post_decision_lifecycle_event(
            decision,
            ids,
            event_type="DATA_UNSAFE_DECISION",
            decision_summary_payload=summary,
            data_truth_payload=base_record,
            recovery_payload={**base_record, "event_type": "DATA_UNSAFE_FAST_FAIL", "alert_policy": "THROTTLED", "console_policy": "COMPACT", "trade_policy": "NO_TRADE_FAIL_CLOSED"},
            risk_payload=self._with_ids(getattr(decision, "risk_snapshot", {}) or {}, ids),
            portfolio_risk_payload=self._with_ids(getattr(decision, "risk_snapshot", {}) or {}, ids),
            alert_payload_hint=alert_hint,
            alert_allowed=self._data_unsafe_alert_allowed(instrument, normalized_reason),
            source_stage="POST_DECISION_DATA_UNSAFE_FAST_FAIL",
        )

    def _normalize_data_unsafe_reason(self, reason: str) -> str:
        text = str(reason or "").upper()
        if "KITE CLIENT UNAVAILABLE" in text or "KITE_API_KEY" in text or "KITE_ACCESS_TOKEN" in text:
            return "KITE_CLIENT_UNAVAILABLE"
        if "STALE OPTION QUOTE" in text:
            return "STALE_OPTION_QUOTES"
        if "FEED STALE" in text or "TIMESTAMP" in text:
            return "FEED_STALE_OR_TIMESTAMP_MISSING"
        if "INSTRUMENT" in text:
            return "INSTRUMENT_MASTER_OR_SYMBOL_RESOLUTION"
        return "DATA_UNSAFE"

    def _data_unsafe_recovery_action(self, reason: str) -> str:
        code = self._normalize_data_unsafe_reason(reason)
        if code == "KITE_CLIENT_UNAVAILABLE":
            return "CHECK_KITE_CREDENTIALS_SESSION_AND_LOCAL_CONFIG"
        if code == "STALE_OPTION_QUOTES":
            return "REQUEST_FRESH_OPTION_QUOTES_NEXT_CYCLE_AND_KEEP_TRADE_BLOCKED"
        if code == "FEED_STALE_OR_TIMESTAMP_MISSING":
            return "REQUEST_FRESH_KITE_SNAPSHOT_NEXT_CYCLE_AND_KEEP_TRADE_BLOCKED"
        if code == "INSTRUMENT_MASTER_OR_SYMBOL_RESOLUTION":
            return "REFRESH_INSTRUMENT_MASTER_AND_RETRY"
        return "BLOCK_TRADE_SKIP_HEAVY_ANALYSIS_RETRY_NEXT_CYCLE"

    def _prepare_warm_states_for_cycle(self, instruments: list[str], cycle_id: int | str | None) -> list[Dict[str, Any]]:
        if not bool(self.settings.get("versioned_state.prepare_before_scan", True)):
            return []
        if not hasattr(self, "pipeline") or not hasattr(getattr(self, "pipeline", None), "prepare_warm_state"):
            return []
        started = time.perf_counter()
        rows: list[Dict[str, Any]] = []
        max_workers = min(
            max(1, len(instruments or [])),
            int(self.settings.get("versioned_state.prepare_workers", self.settings.get("runtime.parallel_symbol_scan_workers", len(instruments or []) or 1)) or 1),
        )

        def _prepare(symbol: str) -> Dict[str, Any]:
            result = self.pipeline.prepare_warm_state(symbol, cycle_id=str(cycle_id or ""))
            payload = result.to_dict()
            payload.setdefault("timestamp", datetime.now().isoformat())
            payload.setdefault("cycle", cycle_id)
            payload.setdefault("trade_hot_path", False)
            payload.setdefault("current_decision_waits_for_prepare", False)
            return payload

        try:
            if bool(self.settings.get("versioned_state.parallel_prepare_enabled", True)) and len(instruments) > 1:
                with ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="oe-warm-state") as executor:
                    for payload in executor.map(_prepare, instruments):
                        rows.append(payload)
            else:
                for symbol in instruments:
                    rows.append(_prepare(symbol))
        except Exception as exc:
            rows.append({
                "timestamp": datetime.now().isoformat(),
                "cycle": cycle_id,
                "status": "WARM_STATE_PREPARE_CYCLE_ERROR",
                "reason": repr(exc),
                "trade_hot_path": False,
                "current_decision_waits_for_prepare": False,
            })
        elapsed_ms = round((time.perf_counter() - started) * 1000.0, 3)
        summary = {
            "timestamp": datetime.now().isoformat(),
            "cycle": cycle_id,
            "status": "WARM_STATE_PREPARE_CYCLE_COMPLETED",
            "elapsed_ms": elapsed_ms,
            "symbols": list(instruments or []),
            "prepared_count": sum(1 for r in rows if str(r.get("status")) == "WARM_STATE_READY"),
            "failed_count": sum(1 for r in rows if str(r.get("status")) != "WARM_STATE_READY"),
            "trade_hot_path": False,
            "current_decision_waits_for_prepare": False,
            "versioned_state_store_metrics": self.pipeline.versioned_state_store.metrics() if hasattr(getattr(self, "pipeline", None), "versioned_state_store") else {},
            "instrument_universe_store_metrics": self.instrument_universe_store.metrics() if hasattr(self, "instrument_universe_store") else {},
        }
        try:
            self.logs.log("warm_state_preparation", summary)
            for row in rows:
                self.logs.log("warm_state_preparation", row)
        except Exception:
            pass
        return rows

    def run_cycle(self, cycle_id: int | str | None = None):
        """Run one market scan cycle with symbol-level parallelism and hard SLA diagnostics.

        Institution-grade rule:
        - NIFTY/BANKNIFTY scans are isolated and may run in parallel.
        - Each symbol has its own timeout budget.
        - Decision/risk/execution gates remain inside the symbol pipeline and are
          never bypassed or evaluated asynchronously after order approval.
        - Timeout is not a normal NO_TRADE hide; it is a diagnostic BLOCK event
          that names the active stage that exceeded SLA.
        """
        instruments = self.settings.get("instruments.enabled", []) or [self.settings.get("instruments.default", "BANKNIFTY")]
        instruments = [str(x).upper() for x in instruments if str(x or "").strip()]
        if not instruments:
            instruments = ["BANKNIFTY"]

        warn_symbol_seconds = float(self.settings.get("runtime.warn_symbol_scan_seconds", 2) or 2)
        max_symbol_seconds = float(self.settings.get("runtime.max_symbol_scan_seconds", 8) or 8)
        max_cycle_seconds = float(self.settings.get("runtime.max_cycle_scan_seconds", max_symbol_seconds * max(1, len(instruments))) or (max_symbol_seconds * max(1, len(instruments))))
        hard_timeout_enabled = bool(self.settings.get("runtime.enforce_symbol_scan_timeout", True))
        parallel_enabled = bool(self.settings.get("runtime.parallel_symbol_scan_enabled", True)) and len(instruments) > 1
        max_workers = min(len(instruments), int(self.settings.get("runtime.parallel_symbol_scan_workers", len(instruments)) or len(instruments)))
        console_verbosity = str(self.settings.get("runtime.console_scan_verbosity", "slow_only") or "slow_only").lower()
        print_started = bool(self.settings.get("runtime.print_symbol_scan_started", console_verbosity not in {"quiet", "slow_only"}))
        print_completed = bool(self.settings.get("runtime.print_symbol_scan_completed", True))
        warm_state_rows = self._prepare_warm_states_for_cycle(instruments, cycle_id)
        cycle_started = datetime.now()
        self._current_cycle_id = cycle_id

        def _emit_started(instrument: str) -> None:
            self._active_symbol_stage[instrument] = "SYMBOL_SCAN_STARTING"
            if not hasattr(self, "_symbol_stage_diagnostics"):
                self._symbol_stage_diagnostics = {}
            if not hasattr(self, "_symbol_stage_diagnostics_by_decision"):
                self._symbol_stage_diagnostics_by_decision = {}
            if not hasattr(self, "_late_decisions_after_timeout"):
                self._late_decisions_after_timeout = {}
            if not hasattr(self, "_timed_out_symbol_scans"):
                self._timed_out_symbol_scans = {}
            self._symbol_stage_diagnostics[instrument] = {"stage_timings_ms": {}, "completed_stages": [], "skipped_stages": [], "failed_stages": [], "cycle": cycle_id, "decision_id": ""}
            if print_started or console_verbosity == "debug":
                print(json.dumps({
                    "status": "SYMBOL_SCAN_STARTED",
                    "instrument": instrument,
                    "timestamp": datetime.now().isoformat(),
                    "cycle": cycle_id,
                    "sla_warn_seconds": warn_symbol_seconds,
                    "sla_max_seconds": max_symbol_seconds,
                    "parallel_symbol_scan_enabled": parallel_enabled,
                    "hard_timeout_enabled": hard_timeout_enabled,
                    "note": "Starting fast data-truth precheck before heavy analysis.",
                }, indent=2, ensure_ascii=False), flush=True)

        def _scan_one(instrument: str):
            _emit_started(instrument)
            return self.run_once(instrument=instrument)

        def _timeout_payload(instrument: str, started_at: datetime) -> Dict[str, Any]:
            timeout_stage = self._active_symbol_stage.get(instrument, "UNKNOWN")
            diag = dict(getattr(self, "_symbol_stage_diagnostics", {}).get(instrument, {}) or {})
            stage_timings = dict(diag.get("stage_timings_ms") or {})
            # v11_28_131: preserve an in-progress elapsed timer even if the worker
            # times out before the stage can emit a COMPLETED event. This closes the
            # blind spot where stage_timings_ms could still be empty while a stage was
            # actively stuck.
            active_started = (diag.get("stage_started_monotonic") or {}).get(timeout_stage)
            if active_started is not None:
                try:
                    stage_timings.setdefault(f"{timeout_stage}_in_progress_ms", round((time.perf_counter() - float(active_started)) * 1000.0, 3))
                except Exception:
                    pass
            if not stage_timings:
                stage_timings["symbol_scan_elapsed_ms"] = round((datetime.now() - started_at).total_seconds() * 1000.0, 3)
            clean_timings = duration_timing_items(stage_timings) or stage_timings
            slowest_stage, slowest_stage_ms = slowest_duration_stage(stage_timings)
            if slowest_stage == "NONE":
                slowest_stage = timeout_stage
                slowest_stage_ms = 0.0
            stage_timings = dict(clean_timings)
            completed_stages = list(dict.fromkeys(diag.get("completed_stages", []) or []))
            skipped_stages = list(dict.fromkeys(diag.get("skipped_stages", []) or []))
            failed_stages = list(dict.fromkeys(diag.get("failed_stages", []) or []))
            completed_stages, ordering_warning = self._stage_ordered_prefix(completed_stages, timeout_stage)
            timeout_snapshot = {
                "status": "STAGE_TRACKER_TIMEOUT_SNAPSHOT",
                "instrument": instrument,
                "cycle": cycle_id,
                "decision_id": diag.get("decision_id", ""),
                "active_stage": timeout_stage,
                "completed_stages": completed_stages,
                "stage_tracker_ordering_warning": ordering_warning,
                "timestamp": datetime.now().isoformat(),
            }
            try:
                print(json.dumps(timeout_snapshot, default=str), flush=True)
            except Exception:
                pass
            return {
                "status": "SYMBOL_SCAN_TIMEOUT_BREACHED",
                "instrument": instrument,
                "cycle": cycle_id,
                "elapsed_seconds": round((datetime.now() - started_at).total_seconds(), 3),
                "sla_max_seconds": max_symbol_seconds,
                "active_stage": timeout_stage,
                "decision_id": diag.get("decision_id", ""),
                "last_completed_stage": diag.get("last_completed_stage", ""),
                "completed_stages": completed_stages,
                "skipped_stages": skipped_stages,
                "failed_stages": failed_stages,
                "stage_tracker_ordering_warning": ordering_warning,
                "stage_timings_ms": stage_timings,
                "slowest_stage": slowest_stage,
                "slowest_stage_ms": slowest_stage_ms,
                "risk_action_after_timeout": "BLOCK",
                "root_cause_action": "Fix the blocking active_stage/module; timeout decision only protects the market loop from freezing.",
            }

        def _complete_record(instrument: str, result: Any, started_at: datetime, timed_out: bool, timeout_stage: str = "") -> Dict[str, Any]:
            elapsed = round((datetime.now() - started_at).total_seconds(), 3)
            status = getattr(getattr(result, "status", None), "value", getattr(result, "status", "UNKNOWN"))
            elapsed_ms = float(elapsed) * 1000.0
            threshold_ms = float(max_symbol_seconds or 0.0) * 1000.0
            elapsed_breached = bool(elapsed > max_symbol_seconds)
            watchdog_triggered = bool(timed_out)
            timeout_breached = bool(elapsed_breached or watchdog_triggered)
            if elapsed_breached and watchdog_triggered:
                timeout_breach_source = "BOTH"
            elif elapsed_breached:
                timeout_breach_source = "ELAPSED"
            elif watchdog_triggered:
                timeout_breach_source = "WATCHDOG"
            else:
                timeout_breach_source = "NONE"
            sla_status = "OK"
            if timeout_breached:
                sla_status = "BREACHED"
            elif elapsed > warn_symbol_seconds:
                sla_status = "SLOW"
            decision_intel = getattr(result, "decision_intelligence", {}) or {}
            # v11_28_131: merge snapshot + decision-pipeline timings. v11_28_130
            # used an OR chain, so a non-empty snapshot timing map could hide the
            # more important decision_latency_summary in successful scans.
            stage_timings = {}
            try:
                stage_timings.update(dict(decision_intel.get("snapshot_stage_timings_ms") or {}))
            except Exception:
                pass
            try:
                stage_timings.update(dict((decision_intel.get("decision_latency_summary") or {}).get("stage_timings_ms") or {}))
            except Exception:
                pass
            if not stage_timings and instrument in getattr(self, "_symbol_stage_diagnostics", {}):
                stage_timings.update(dict((self._symbol_stage_diagnostics.get(instrument) or {}).get("stage_timings_ms") or {}))
            data_diag = decision_intel.get("data_quality_diagnostics") or {}
            decision_created_before_timeout = self._scan_record_decision_created_before_timeout(
                result,
                timeout_stage=timeout_stage,
                decision_intel=decision_intel,
            )
            scan_health = ScanHealthTruth.from_elapsed(
                decision_id=str(getattr(result, "decision_id", "") or ""),
                symbol=str(instrument or getattr(result, "instrument", "UNKNOWN") or "UNKNOWN"),
                cycle_id=str(cycle_id or ""),
                elapsed_ms=elapsed_ms,
                sla_threshold_ms=threshold_ms,
                watchdog_triggered=watchdog_triggered,
                timeout_detected_stage=timeout_stage if watchdog_triggered else "",
                stage_timings_ms=stage_timings,
                decision_created_before_timeout=decision_created_before_timeout,
            )
            envelope = build_decision_health_envelope(
                decision_status=getattr(result, "status", "UNKNOWN"),
                primary_reject_reason=str(getattr(result, "primary_reject_reason", "") or ""),
                rejection_stage=str(getattr(result, "rejection_stage", "") or ""),
                final_action=str(getattr(result, "final_action", "") or ""),
                elapsed_ms_total=elapsed_ms,
                trading_core_budget_ms=float(getattr(self, "settings", None).get("trading_core.max_elapsed_ms", 5000) if getattr(self, "settings", None) is not None else 5000),
                sla_threshold_ms=threshold_ms,
                watchdog_triggered=watchdog_triggered,
                elapsed_breached=elapsed_breached,
                timeout_visible_stage=timeout_stage if watchdog_triggered else "",
                stage_timings_ms=stage_timings,
                decision_created_before_timeout=decision_created_before_timeout,
            )
            try:
                attach_truth(result, scan_health=scan_health)
                apply_decision_health_envelope(result, envelope)
                result.decision_truth = (getattr(result, "decision_intelligence", {}) or {}).get("decision_truth", {})
                result.scan_health_truth = {**scan_health.to_dict(), "decision_health_envelope": envelope.to_dict()}
            except Exception:
                pass
            envelope_dict = envelope.to_dict()
            perf = {
                "status": "SYMBOL_SCAN_COMPLETED",
                "instrument": instrument,
                "cycle": cycle_id,
                "decision_status": status,
                "elapsed_seconds": elapsed,
                "elapsed_ms": elapsed_ms,
                "sla_status": sla_status,
                "final_sla_status": sla_status,
                "elapsed_breached": elapsed_breached,
                "watchdog_triggered": watchdog_triggered,
                "timeout_breached": timeout_breached,
                "timeout_breach_source": timeout_breach_source,
                "scan_health_status": scan_health.sla_status,
                "scan_health_truth": {**scan_health.to_dict(), "decision_health_envelope": envelope_dict},
                "trading_core_status": envelope_dict.get("trading_core_status"),
                "safety_status": envelope_dict.get("safety_status"),
                "advanced_status": envelope_dict.get("advanced_status"),
                "side_effect_status": envelope_dict.get("side_effect_status"),
                "trade_eligibility_status": envelope_dict.get("trade_eligibility_status"),
                "trade_eligible": envelope_dict.get("trade_eligibility_status") == "TRADE_ELIGIBLE",
                "blocking_layer": envelope_dict.get("blocking_layer"),
                "blocking_reason": envelope_dict.get("blocking_reason"),
                "elapsed_ms_trading_core": envelope_dict.get("elapsed_ms_trading_core"),
                "elapsed_ms_advanced_layers": envelope_dict.get("elapsed_ms_advanced_layers"),
                "elapsed_ms_side_effects": envelope_dict.get("elapsed_ms_side_effects"),
                "decision_created_before_timeout": envelope_dict.get("decision_created_before_timeout"),
                "timeout_visible_stage": envelope_dict.get("timeout_visible_stage"),
                "timeout_real_root_stage": envelope_dict.get("timeout_real_root_stage"),
                "active_stage_on_timeout": timeout_stage if watchdog_triggered else "",
                "primary_reject_reason": getattr(result, "primary_reject_reason", ""),
                "stage_timings_ms": stage_timings,
                "stale_quote_diagnostic_count": len((data_diag.get("stale_quote_rows") if isinstance(data_diag, dict) else []) or []),
                "stale_quote_diagnostics_sample": ((data_diag.get("stale_quote_rows") if isinstance(data_diag, dict) else []) or [])[:5],
            }
            should_print = print_completed and (console_verbosity != "slow_only" or sla_status != "OK" or timed_out)
            if should_print:
                print(json.dumps(perf, indent=2, ensure_ascii=False), flush=True)
            if sla_status != "OK" or timed_out:
                try:
                    self.logs.log("scan_performance", {**perf, "timestamp": datetime.now().isoformat(), "cycle_elapsed_seconds": round((datetime.now() - cycle_started).total_seconds(), 3)})
                except Exception:
                    pass
            if not timed_out:
                self._active_symbol_stage.pop(instrument, None)
            return perf

        results_by_instrument: Dict[str, Any] = {}
        started_by_instrument: Dict[str, datetime] = {}
        perf_by_instrument: Dict[str, Dict[str, Any]] = {}

        if parallel_enabled:
            print(json.dumps({
                "status": "PARALLEL_SYMBOL_SCAN_STARTED",
                "cycle": cycle_id,
                "instruments": instruments,
                "workers": max_workers,
                "per_symbol_timeout_seconds": max_symbol_seconds,
                "cycle_timeout_seconds": max_cycle_seconds,
                "decision_gate_order": "per-symbol data truth -> strategy -> risk -> execution; no cross-symbol shared decision state",
            }, indent=2, ensure_ascii=False), flush=True)
            executor = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="oe-symbol-scan")
            future_by_inst: Dict[str, Any] = {}
            try:
                for instrument in instruments:
                    started_by_instrument[instrument] = datetime.now()
                    future_by_inst[instrument] = executor.submit(_scan_one, instrument)
                for instrument in instruments:
                    future = future_by_inst[instrument]
                    started_at = started_by_instrument[instrument]
                    remaining = max(0.01, max_symbol_seconds - (datetime.now() - started_at).total_seconds()) if hard_timeout_enabled else None
                    try:
                        result = future.result(timeout=remaining) if hard_timeout_enabled else future.result()
                        results_by_instrument[instrument] = result
                        perf_by_instrument[instrument] = _complete_record(instrument, result, started_at, False)
                    except FutureTimeoutError:
                        diag = _timeout_payload(instrument, started_at)
                        print(json.dumps(diag, indent=2, ensure_ascii=False), flush=True)
                        try:
                            self.logs.log("scan_performance", {**diag, "timestamp": datetime.now().isoformat()})
                        except Exception:
                            pass
                        active_stage = str(diag.get("active_stage") or "UNKNOWN")
                        self._timed_out_symbol_scans[instrument] = {"cycle": cycle_id, "decision_id": diag.get("decision_id", ""), "diagnostics": dict(diag), "timed_out_at": datetime.now().isoformat()}
                        result = self._timeout_decision(instrument, max_symbol_seconds, active_stage, diag)
                        try:
                            self._timed_out_symbol_scans[instrument]["decision_id"] = getattr(result, "decision_id", "")
                        except Exception:
                            pass
                        results_by_instrument[instrument] = result
                        perf_by_instrument[instrument] = _complete_record(instrument, result, started_at, True, active_stage)
                    except Exception as exc:
                        active_stage = self._active_symbol_stage.get(instrument, "EXCEPTION")
                        classification = self._scan_exception_classification(exc)
                        diag = {
                            "status": "SYMBOL_SCAN_EXCEPTION",
                            "instrument": instrument,
                            "active_stage": active_stage,
                            "exception_stage": active_stage,
                            "exception_class": exc.__class__.__name__,
                            "exception_message": str(exc),
                            "reason": repr(exc),
                            "classification": classification,
                        }
                        print(json.dumps(diag, indent=2, ensure_ascii=False), flush=True)
                        result = self._pipeline_exception_decision(instrument, active_stage, exc, diag)
                        results_by_instrument[instrument] = result
                        perf_by_instrument[instrument] = _complete_record(instrument, result, started_at, False, active_stage)
            finally:
                # Do not block the market loop on stuck worker cleanup.  Kite/network
                # stage timeouts should normally complete; this protects against any
                # remaining non-cooperative third-party call while diagnostics expose it.
                executor.shutdown(wait=False, cancel_futures=True)
        else:
            for instrument in instruments:
                started_at = datetime.now()
                started_by_instrument[instrument] = started_at
                if hard_timeout_enabled:
                    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix=f"oe-scan-{instrument}")
                    future = executor.submit(_scan_one, instrument)
                    try:
                        result = future.result(timeout=max_symbol_seconds)
                    except FutureTimeoutError:
                        diag = _timeout_payload(instrument, started_at)
                        print(json.dumps(diag, indent=2, ensure_ascii=False), flush=True)
                        try:
                            self.logs.log("scan_performance", {**diag, "timestamp": datetime.now().isoformat()})
                        except Exception:
                            pass
                        active_stage = str(diag.get("active_stage") or "UNKNOWN")
                        self._timed_out_symbol_scans[instrument] = {"cycle": cycle_id, "decision_id": diag.get("decision_id", ""), "diagnostics": dict(diag), "timed_out_at": datetime.now().isoformat()}
                        result = self._timeout_decision(instrument, max_symbol_seconds, active_stage, diag)
                        try:
                            self._timed_out_symbol_scans[instrument]["decision_id"] = getattr(result, "decision_id", "")
                        except Exception:
                            pass
                        perf_by_instrument[instrument] = _complete_record(instrument, result, started_at, True, active_stage)
                    except Exception as exc:
                        active_stage = self._active_symbol_stage.get(instrument, "EXCEPTION")
                        diag = {"status": "SYMBOL_SCAN_EXCEPTION", "instrument": instrument, "active_stage": active_stage, "exception_stage": active_stage, "exception_class": exc.__class__.__name__, "exception_message": str(exc), "reason": repr(exc), "classification": self._scan_exception_classification(exc)}
                        print(json.dumps(diag, indent=2, ensure_ascii=False), flush=True)
                        result = self._pipeline_exception_decision(instrument, active_stage, exc, diag)
                        perf_by_instrument[instrument] = _complete_record(instrument, result, started_at, False, active_stage)
                    finally:
                        executor.shutdown(wait=False, cancel_futures=True)
                else:
                    try:
                        result = _scan_one(instrument)
                    except Exception as exc:
                        active_stage = self._active_symbol_stage.get(instrument, "EXCEPTION")
                        diag = {"status": "SYMBOL_SCAN_EXCEPTION", "instrument": instrument, "active_stage": active_stage, "exception_stage": active_stage, "exception_class": exc.__class__.__name__, "exception_message": str(exc), "reason": repr(exc), "classification": self._scan_exception_classification(exc)}
                        print(json.dumps(diag, indent=2, ensure_ascii=False), flush=True)
                        result = self._pipeline_exception_decision(instrument, active_stage, exc, diag)
                results_by_instrument[instrument] = result
                if instrument not in perf_by_instrument:
                    perf_by_instrument[instrument] = _complete_record(instrument, result, started_at, False)

        cycle_elapsed = round((datetime.now() - cycle_started).total_seconds(), 3)
        cycle_truth = self._aggregate_cycle_sla_status(perf_by_instrument, cycle_elapsed, max_cycle_seconds)
        cycle_sla = str(cycle_truth.get("cycle_sla_status") or "UNKNOWN")
        publisher_metrics = getattr(getattr(self, "_async_publisher_hub", None), "metrics", lambda: {})()
        repair_metrics = getattr(getattr(getattr(self, "pipeline", None), "api_repair_scheduler", None), "metrics", lambda: {})()
        bulkhead_metrics = self._executor_bulkhead_metrics()
        professional_latency_report = ProfessionalLatencyReportBuilder().build(
            list(perf_by_instrument.values()),
            extra_metrics={**publisher_metrics, **repair_metrics, **bulkhead_metrics},
        )
        cycle_perf = {
            "status": "CYCLE_SCAN_COMPLETED",
            "cycle": cycle_id,
            "elapsed_seconds": cycle_elapsed,
            **cycle_truth,
            "sla_status": cycle_sla,
            "parallel_symbol_scan_enabled": parallel_enabled,
            "warm_state_preparation": {
                "enabled": bool(self.settings.get("versioned_state.prepare_before_scan", True)),
                "prepared_count": sum(1 for r in warm_state_rows if str(r.get("status")) == "WARM_STATE_READY"),
                "failed_count": sum(1 for r in warm_state_rows if str(r.get("status")) != "WARM_STATE_READY"),
                "trade_hot_path": False,
            },
            "symbol_performance": perf_by_instrument,
            "publisher_metrics": publisher_metrics,
            "repair_queue_metrics": repair_metrics,
            "executor_bulkhead_metrics": bulkhead_metrics,
            "professional_latency_report": professional_latency_report,
        }
        if console_verbosity != "quiet":
            print(json.dumps(cycle_perf, indent=2, ensure_ascii=False), flush=True)
        if cycle_sla != "OK":
            try:
                self.logs.log("scan_performance", {**cycle_perf, "timestamp": datetime.now().isoformat()})
            except Exception:
                pass
        self._enqueue_api_repair_processing(cycle_id)
        return [results_by_instrument.get(instrument) for instrument in instruments if instrument in results_by_instrument]

    @staticmethod
    def _aggregate_cycle_sla_status(perf_by_instrument: Dict[str, Dict[str, Any]], cycle_elapsed: float, max_cycle_seconds: float) -> Dict[str, Any]:
        cycle_elapsed_status = "OK" if float(cycle_elapsed or 0.0) <= float(max_cycle_seconds or 0.0) else "BREACHED"
        child_statuses = {k: str((v or {}).get("sla_status") or "UNKNOWN") for k, v in (perf_by_instrument or {}).items()}
        child_symbol_breach_count = sum(1 for s in child_statuses.values() if s == "BREACHED")
        child_symbol_slow_count = sum(1 for s in child_statuses.values() if s == "SLOW")
        child_symbol_exception_count = sum(
            1 for v in (perf_by_instrument or {}).values()
            if str((v or {}).get("decision_status") or "").upper() in {"PIPELINE_STAGE_EXCEPTION", "NOT_CREATED_DUE_TO_PIPELINE_EXCEPTION"}
            or str((v or {}).get("primary_reject_reason") or "").startswith("PIPELINE_STAGE_EXCEPTION")
        )
        if child_symbol_exception_count:
            cycle_sla = "FAILED_CHILD_EXCEPTION"
        elif child_symbol_breach_count == len(child_statuses) and child_statuses:
            cycle_sla = "BREACHED_CHILD_SCANS"
        elif child_symbol_breach_count:
            cycle_sla = "DEGRADED_CHILD_BREACHES"
        elif child_symbol_slow_count:
            cycle_sla = "DEGRADED_CHILD_SLOW"
        else:
            cycle_sla = cycle_elapsed_status
        return {
            "cycle_elapsed_status": cycle_elapsed_status,
            "cycle_sla_status": cycle_sla,
            "child_symbol_breach_count": child_symbol_breach_count,
            "child_symbol_slow_count": child_symbol_slow_count,
            "child_symbol_exception_count": child_symbol_exception_count,
            "child_symbol_status_map": child_statuses,
            "worst_child_symbol_status": "BREACHED" if child_symbol_breach_count else ("SLOW" if child_symbol_slow_count else "OK"),
            "cycle_truth_message": "Cycle elapsed can be OK while child symbol health is degraded; child health is authoritative for market validation." if cycle_sla != "OK" else "Cycle and child symbol health OK.",
        }

    def _set_symbol_stage(self, instrument: str | None, stage: str) -> None:
        if instrument:
            symbol = str(instrument)
            self._active_symbol_stage[symbol] = stage
            diag = getattr(self, "_symbol_stage_diagnostics", {}).setdefault(symbol, {})
            diag.setdefault("stage_timings_ms", {})
            diag.setdefault("completed_stages", [])
            diag.setdefault("skipped_stages", [])
            diag.setdefault("failed_stages", [])
            diag["active_stage"] = stage
            diag["cycle"] = getattr(self, "_current_cycle_id", None)

    def _stage_ordered_prefix(self, completed: list[str], active_stage: str) -> tuple[list[str], str]:
        """Return completed stages that are logically before the active timeout stage.

        v11_28_134: timeout logs showed impossible diagnostics where active_stage was
        an early stage but completed_stages contained later stages and even
        DECISION_PIPELINE_TOTAL. This helper prevents stale/future stages from being
        reported as part of the timeout snapshot.
        """
        if not completed:
            return [], ""
        order = {name: i for i, name in enumerate(DEFAULT_STAGE_ORDER)}
        active = str(active_stage or "")
        if active.endswith("_in_progress_ms"):
            active = active[:-len("_in_progress_ms")]
        active_idx = order.get(active)
        out: list[str] = []
        warning = ""
        for st in completed:
            st_s = str(st)
            if st_s == "DECISION_PIPELINE_TOTAL":
                warning = warning or "DECISION_PIPELINE_TOTAL_REMOVED_FROM_TIMEOUT_COMPLETED_STAGES"
                continue
            idx = order.get(st_s)
            if active_idx is not None and idx is not None and idx > active_idx:
                warning = warning or f"FUTURE_STAGE_REMOVED_AFTER_ACTIVE_STAGE:{active}->{st_s}"
                continue
            if st_s not in out:
                out.append(st_s)
        return out, warning

    def _record_stage_event(self, instrument: str | None, event: Dict[str, Any]) -> None:
        if not instrument:
            return
        symbol = str(instrument)
        stage = str(event.get("stage") or event.get("active_stage") or "UNKNOWN")
        status = str(event.get("status") or "")
        cycle = event.get("cycle", getattr(self, "_current_cycle_id", None))
        decision_id = str(event.get("decision_id") or "")

        if status == "DECISION_PIPELINE_STARTED" or (decision_id and decision_id != str((self._symbol_stage_diagnostics.get(symbol) or {}).get("decision_id") or "")):
            diag = {
                "stage_timings_ms": {},
                "completed_stages": [],
                "skipped_stages": [],
                "failed_stages": [],
                "stage_started_monotonic": {},
                "cycle": cycle,
                "decision_id": decision_id,
                "symbol": symbol,
            }
            self._symbol_stage_diagnostics[symbol] = diag
            self._symbol_stage_diagnostics_by_decision[(symbol, cycle, decision_id)] = diag
            try:
                print(json.dumps({
                    "status": "STAGE_TRACKER_CREATED",
                    "instrument": symbol,
                    "symbol": symbol,
                    "cycle": cycle,
                    "decision_id": decision_id,
                    "timestamp": datetime.now().isoformat(),
                }, default=str), flush=True)
            except Exception:
                pass
        else:
            diag = getattr(self, "_symbol_stage_diagnostics", {}).setdefault(symbol, {"stage_timings_ms": {}, "completed_stages": [], "skipped_stages": [], "failed_stages": [], "stage_started_monotonic": {}, "cycle": cycle, "decision_id": decision_id})

        diag["cycle"] = cycle
        if decision_id:
            diag["decision_id"] = decision_id
        diag["last_event_status"] = status
        diag["last_event_at"] = event.get("timestamp") or datetime.now().isoformat()

        if status.endswith("STARTED") and status != "DECISION_PIPELINE_STARTED":
            self._active_symbol_stage[symbol] = stage
            diag["active_stage"] = stage
            diag.setdefault("stage_started_monotonic", {})[stage] = time.perf_counter()
            diag["last_started_stage"] = stage
        elif status == "DECISION_PIPELINE_STARTED":
            self._active_symbol_stage[symbol] = "DECISION_PIPELINE_RUN_ONCE"
            diag["active_stage"] = "INIT"
        elif status == "DECISION_PIPELINE_COMPLETED":
            # Pipeline is done; do not use DECISION_PIPELINE_TOTAL as the active
            # blocking stage for later timeout diagnostics.
            diag["pipeline_completed"] = True
            diag["pipeline_completed_at"] = event.get("timestamp") or datetime.now().isoformat()

        if "elapsed_ms" in event:
            try:
                diag.setdefault("stage_timings_ms", {})[stage] = round(float(event.get("elapsed_ms") or 0.0), 3)
            except Exception:
                pass
        if "total_ms" in event:
            try:
                diag.setdefault("stage_timings_ms", {})["decision_pipeline_total_ms"] = round(float(event.get("total_ms") or 0.0), 3)
            except Exception:
                pass

        if status.endswith("COMPLETED") and status != "DECISION_PIPELINE_COMPLETED":
            result_status = str(event.get("result_status") or event.get("stage_terminal_status") or "OK").upper()
            self._active_symbol_stage[symbol] = "BETWEEN_STAGES"
            diag["active_stage"] = "BETWEEN_STAGES"
            if result_status == "FAILED":
                diag["last_failed_stage"] = stage
                if stage not in diag.setdefault("failed_stages", []):
                    diag["failed_stages"].append(stage)
            else:
                diag["last_completed_stage"] = stage
                if stage not in diag.setdefault("completed_stages", []):
                    diag["completed_stages"].append(stage)
            try:
                diag.setdefault("stage_started_monotonic", {}).pop(stage, None)
            except Exception:
                pass
        elif status == "DECISION_PIPELINE_COMPLETED":
            if "DECISION_PIPELINE_TOTAL" not in diag.setdefault("completed_stages", []):
                diag["completed_stages"].append("DECISION_PIPELINE_TOTAL")
            try:
                print(json.dumps({
                    "status": "STAGE_TRACKER_COMPLETED",
                    "instrument": symbol,
                    "symbol": symbol,
                    "cycle": cycle,
                    "decision_id": decision_id,
                    "timestamp": datetime.now().isoformat(),
                    "total_ms": event.get("total_ms"),
                }, default=str), flush=True)
            except Exception:
                pass
        elif status.endswith("SKIPPED"):
            if stage not in diag.setdefault("skipped_stages", []):
                diag["skipped_stages"].append(stage)
            diag.setdefault("stage_timings_ms", {}).setdefault(stage, 0.0)
            try:
                diag.setdefault("stage_started_monotonic", {}).pop(stage, None)
            except Exception:
                pass
        elif status.endswith("FAILED"):
            if stage not in diag.setdefault("failed_stages", []):
                diag["failed_stages"].append(stage)
            try:
                diag.setdefault("stage_started_monotonic", {}).pop(stage, None)
            except Exception:
                pass
        if status.endswith("SLOW"):
            diag["slowest_stage"] = stage
            try:
                elapsed_val = float(event.get("elapsed_ms") or 0.0)
                diag["slowest_stage_ms"] = elapsed_val if elapsed_val >= 0 else 0.0
            except Exception:
                diag["slowest_stage_ms"] = 0.0


    def _pipeline_exception_code(self, stage: str, exc: BaseException) -> str:
        stage_key = str(stage or "UNKNOWN").upper()
        exc_name = exc.__class__.__name__
        if isinstance(exc, ScanDeadlineExceeded) or exc_name == "ScanDeadlineExceeded":
            return "SCAN_DEADLINE_EXCEEDED"
        if stage_key == "EVENT_CONTEXT" and exc_name in {"NameError", "ImportError", "AttributeError", "TypeError", "ValueError"}:
            return "CODE_ERROR_EVENT_CONTEXT"
        return "STAGE_RUNTIME_EXCEPTION"

    def _scan_exception_classification(self, exc: BaseException) -> str:
        if isinstance(exc, ScanDeadlineExceeded) or exc.__class__.__name__ == "ScanDeadlineExceeded":
            return "SCAN_DEADLINE_EXCEEDED"
        return "PIPELINE_STAGE_EXCEPTION"

    def _scan_record_decision_created_before_timeout(self, result: Any, *, timeout_stage: str = "", decision_intel: Dict[str, Any] | None = None) -> bool:
        """Return materialized-decision truth for scan performance records.

        A synthetic timeout/exception decision always has a decision_id, so the
        id alone is not evidence that a real trading decision existed before the
        timeout. Prefer authoritative nested truth fields produced by the
        decision path, then fall back only for normal completed decisions.
        """
        intel = decision_intel if isinstance(decision_intel, dict) else {}
        for key in ("decision_created_before_timeout",):
            if key in intel:
                return bool(intel.get(key))
        for container_key in ("trading_core_envelope", "scan_decision_health_envelope"):
            container = intel.get(container_key)
            if isinstance(container, dict) and "decision_created_before_timeout" in container:
                return bool(container.get("decision_created_before_timeout"))
        scan_truth = intel.get("scan_health_truth")
        if isinstance(scan_truth, dict):
            if "decision_created_before_timeout" in scan_truth:
                return bool(scan_truth.get("decision_created_before_timeout"))
            envelope = scan_truth.get("decision_health_envelope")
            if isinstance(envelope, dict) and "decision_created_before_timeout" in envelope:
                return bool(envelope.get("decision_created_before_timeout"))
        decision_truth = getattr(result, "decision_truth", None)
        if not isinstance(decision_truth, dict):
            decision_truth = intel.get("decision_truth")
        if isinstance(decision_truth, dict) and "decision_completed" in decision_truth:
            return bool(decision_truth.get("decision_completed"))
        primary = str(getattr(result, "primary_reject_reason", "") or "").upper()
        if (
            intel.get("scan_timeout")
            or intel.get("scan_deadline_exceeded")
            or intel.get("pipeline_stage_exception")
            or "SCAN_TIMEOUT" in primary
            or "SCAN_DEADLINE_EXCEEDED" in primary
            or "PIPELINE_STAGE_EXCEPTION" in primary
        ):
            return False
        if timeout_stage:
            return self._decision_materialized_before_timeout(timeout_stage, {"decision_id": getattr(result, "decision_id", "")})
        return bool(getattr(result, "decision_id", ""))

    def _pipeline_exception_decision(self, instrument: str, active_stage: str, exc: BaseException, diagnostics: Dict[str, Any]) -> StrategyDecision:
        now = datetime.now()
        exception_class = exc.__class__.__name__
        exception_message = str(exc)
        exception_code = self._pipeline_exception_code(active_stage, exc)
        is_deadline_timeout = exception_code == "SCAN_DEADLINE_EXCEEDED"
        try:
            remaining_ms = float(getattr(exc, "remaining_ms", 0.0) or 0.0)
        except Exception:
            remaining_ms = 0.0
        if is_deadline_timeout:
            reason = f"SCAN_DEADLINE_EXCEEDED: {instrument} stage {active_stage} exhausted scan deadline; remaining_ms={remaining_ms:.1f}"
        else:
            reason = f"PIPELINE_STAGE_EXCEPTION: {exception_code}: {instrument} stage {active_stage} failed with {exception_class}: {exception_message}"
        decision_id = f"DEC-PIPELINE-EXCEPTION-{now.strftime('%Y%m%d-%H%M%S')}-{instrument}"
        chart = ChartIntelligenceSnapshot(
            now, instrument, final_direction="NEUTRAL", chart_score=0.0, confidence=0.0, approved=False,
            reasons=[
                "Chart intelligence not evaluated because scan deadline expired."
                if is_deadline_timeout
                else "Chart intelligence not evaluated because a pipeline stage exception occurred."
            ],
            metadata={"skipped": True, "skip_reason": reason},
        )
        regime = RegimeSnapshot(
            now, MarketRegime.NO_TRADE, 0.0, 0.0, 0.0, 0.0, 0.0,
            reasons=[reason],
            time_segment="NOT_EVALUATED_DUE_TO_TIMEOUT" if is_deadline_timeout else "NOT_EVALUATED_DUE_TO_PIPELINE_EXCEPTION",
        )
        decision_truth = DecisionTruth(
            decision_id=decision_id,
            symbol=instrument,
            decision_status="NOT_CREATED_DUE_TO_SCAN_DEADLINE" if is_deadline_timeout else "NOT_CREATED_DUE_TO_PIPELINE_EXCEPTION",
            trading_reason_code=exception_code, primary_reject_reason=reason, rejection_stage=str(active_stage or "PIPELINE_STAGE_EXCEPTION"),
            selected_strategy="",
            data_truth_status="NOT_EVALUATED_DUE_TO_SCAN_DEADLINE" if is_deadline_timeout else "NOT_EVALUATED_DUE_TO_PIPELINE_EXCEPTION",
            created_at=now.isoformat(),
            source_decision_reason=reason,
            reason_lock_source="SCAN_DEADLINE_EXCEEDED" if is_deadline_timeout else "PIPELINE_STAGE_EXCEPTION",
            decision_completed=False,
        )
        stage_timings_ms = diagnostics.get("stage_timings_ms", {}) if isinstance(diagnostics, dict) else {}
        scan_health = ScanHealthTruth.from_elapsed(
            decision_id=decision_id, symbol=instrument, cycle_id=str(getattr(self, "_current_cycle_id", "") or ""),
            elapsed_ms=0.0, sla_threshold_ms=0.0, watchdog_triggered=is_deadline_timeout,
            timeout_detected_stage=str(active_stage or "") if is_deadline_timeout else "",
            stage_timings_ms=stage_timings_ms,
            decision_created_before_timeout=False,
        )
        envelope = build_decision_health_envelope(
            decision_status=DecisionStatus.NO_TRADE,
            primary_reject_reason=reason,
            rejection_stage=str(active_stage or "PIPELINE_STAGE_EXCEPTION"),
            final_action="NO_TRADE",
            elapsed_ms_total=0.0,
            trading_core_budget_ms=float(getattr(self, "settings", None).get("trading_core.max_elapsed_ms", 5000) if getattr(self, "settings", None) is not None else 5000),
            sla_threshold_ms=0.0,
            watchdog_triggered=is_deadline_timeout,
            elapsed_breached=is_deadline_timeout,
            timeout_visible_stage=str(active_stage or "") if is_deadline_timeout else "",
            stage_timings_ms=stage_timings_ms,
            decision_created_before_timeout=False,
        )
        envelope_dict = envelope.to_dict()
        exception_truth = {
            "exception_truth_status": "SCAN_DEADLINE_EXCEEDED" if is_deadline_timeout else "PIPELINE_STAGE_EXCEPTION",
            "pipeline_exception_code": exception_code,
            "pipeline_exception_stage": str(active_stage or "UNKNOWN"),
            "pipeline_exception_class": exception_class,
            "pipeline_exception_message": exception_message,
            "is_code_error": False if is_deadline_timeout else exception_class in {"NameError", "ImportError", "AttributeError", "TypeError", "ValueError"},
            "is_infrastructure_failure": True,
            "user_facing_reason": reason,
            "scan_health_status": "FAILED_SCAN_DEADLINE" if is_deadline_timeout else "FAILED_PIPELINE_EXCEPTION",
            "decision_truth_status": "NOT_CREATED_DUE_TO_SCAN_DEADLINE" if is_deadline_timeout else "NOT_CREATED_DUE_TO_PIPELINE_EXCEPTION",
            "pipeline_exception_observed_at": now.isoformat(),
            "stage_terminal_status": "TIMEOUT" if is_deadline_timeout else "FAILED",
        }
        decision = StrategyDecision(
            now, DecisionStatus.NO_TRADE, instrument, None, 0.0, regime, [], None, None, None, [reason],
            decision_id=decision_id, market_snapshot_id=f"MS-{decision_id}", option_chain_snapshot_id=f"OC-{decision_id}",
            data_source="SCAN_DEADLINE_EXCEEDED" if is_deadline_timeout else "PIPELINE_STAGE_EXCEPTION",
            risk_snapshot=PortfolioRiskSnapshot.not_evaluated(reason, action="BLOCK"),
            chart_snapshot=chart, primary_reject_reason=reason, rejection_stage=str(active_stage or "PIPELINE_STAGE_EXCEPTION"),
            rejection_severity="BLOCK", final_action="NO_TRADE",
            human_explanation=(
                "The symbol scan exceeded its configured deadline inside the decision pipeline. This is an SLA/infrastructure timeout, not a strategy rejection or code-error rejection."
                if is_deadline_timeout
                else "A code/runtime exception occurred inside the decision pipeline. This is not a normal no-trade or scan-timeout condition."
            ),
            decision_truth=decision_truth.to_dict(), scan_health_truth={**scan_health.to_dict(), "decision_health_envelope": envelope_dict},
            decision_intelligence={
                **exception_truth,
                "pipeline_stage_exception": not is_deadline_timeout,
                "scan_deadline_exceeded": is_deadline_timeout,
                "scan_timeout": is_deadline_timeout,
                "decision_truth": decision_truth.to_dict(),
                "scan_health_truth": {**scan_health.to_dict(), "decision_health_envelope": envelope_dict},
                "trading_core_envelope": {
                    "trading_core_status": envelope_dict.get("trading_core_status"),
                    "safety_status": envelope_dict.get("safety_status"),
                    "advanced_status": envelope_dict.get("advanced_status"),
                    "side_effect_status": envelope_dict.get("side_effect_status"),
                    "trade_eligible": False,
                    "blocking_layer": envelope_dict.get("blocking_layer"),
                    "blocking_reason": envelope_dict.get("blocking_reason"),
                    "elapsed_ms_trading_core": envelope_dict.get("elapsed_ms_trading_core"),
                    "elapsed_ms_total": envelope_dict.get("elapsed_ms_total"),
                    "decision_created_before_timeout": envelope_dict.get("decision_created_before_timeout"),
                },
                "scan_decision_health_envelope": envelope_dict,
                "trading_core_status": envelope_dict.get("trading_core_status"),
                "safety_status": envelope_dict.get("safety_status"),
                "advanced_status": envelope_dict.get("advanced_status"),
                "side_effect_status": envelope_dict.get("side_effect_status"),
                "trade_eligibility_status": envelope_dict.get("trade_eligibility_status"),
                "selected_strategy_display": display_strategy(None),
                "risk_evaluation_status": "NOT_EVALUATED",
                "capital_available_display": "N/A",
                "capital_used_display": "N/A",
                "capital_truth_status": "NOT_EVALUATED",
                "data_quality_diagnostics": {"pipeline_exception": exception_truth},
            },
        )
        self._enqueue_post_decision_lifecycle_event(
            decision, self._ids(decision), event_type="PIPELINE_STAGE_EXCEPTION",
            decision_summary_payload=self._decision_summary_record(decision),
            raw_decision_payload={"status": "PIPELINE_STAGE_EXCEPTION", "instrument": instrument, "decision_id": decision_id, **exception_truth},
            observability_payload={"status": "PIPELINE_STAGE_EXCEPTION", "instrument": instrument, "decision_id": decision_id, **exception_truth},
            alert_allowed=False, source_stage="PIPELINE_STAGE_EXCEPTION",
        )
        return decision

    def _timeout_decision(self, instrument: str, max_seconds: float, active_stage: str, diagnostics: Dict[str, Any]) -> StrategyDecision:
        now = datetime.now()
        reason = f"SCAN_TIMEOUT: {instrument} symbol scan exceeded {max_seconds:.1f}s at stage {active_stage}"
        decision_id = f"DEC-SCAN-TIMEOUT-{now.strftime('%Y%m%d-%H%M%S')}-{instrument}"
        chart = ChartIntelligenceSnapshot(
            now,
            instrument,
            final_direction="NEUTRAL",
            chart_score=0.0,
            confidence=0.0,
            approved=False,
            reasons=["Chart intelligence skipped because scan SLA was breached."],
            metadata={"skipped": True, "skip_reason": reason},
        )
        regime = RegimeSnapshot(
            now,
            MarketRegime.NO_TRADE,
            0.0,
            0.0,
            0.0,
            0.0,
            0.0,
            reasons=[reason],
            time_segment="NOT_EVALUATED_DUE_TO_TIMEOUT",
        )
        decision_truth = DecisionTruth.not_evaluated_due_to_timeout(
            decision_id=decision_id,
            symbol=instrument,
            reason=reason,
            stage="SCAN_SLA_WATCHDOG",
        )
        stage_timings_ms = diagnostics.get("stage_timings_ms", {}) if isinstance(diagnostics, dict) else {}
        decision_created_before_timeout = self._decision_materialized_before_timeout(active_stage, diagnostics)
        scan_health = ScanHealthTruth.from_elapsed(
            decision_id=decision_id,
            symbol=instrument,
            cycle_id=str(getattr(self, "_current_cycle_id", "") or ""),
            elapsed_ms=float(max_seconds or 0.0) * 1000.0,
            sla_threshold_ms=float(max_seconds or 0.0) * 1000.0,
            watchdog_triggered=True,
            timeout_detected_stage=active_stage,
            stage_timings_ms=stage_timings_ms,
            decision_created_before_timeout=decision_created_before_timeout,
        )
        envelope = build_decision_health_envelope(
            decision_status=DecisionStatus.NO_TRADE,
            primary_reject_reason=reason,
            rejection_stage="SCAN_SLA_WATCHDOG",
            final_action="NO_TRADE",
            elapsed_ms_total=float(max_seconds or 0.0) * 1000.0,
            trading_core_budget_ms=float(getattr(self, "settings", None).get("trading_core.max_elapsed_ms", 5000) if getattr(self, "settings", None) is not None else 5000),
            sla_threshold_ms=float(max_seconds or 0.0) * 1000.0,
            watchdog_triggered=True,
            elapsed_breached=True,
            timeout_visible_stage=active_stage,
            stage_timings_ms=stage_timings_ms,
            decision_created_before_timeout=decision_created_before_timeout,
        )
        envelope_dict = envelope.to_dict()
        decision = StrategyDecision(
            now,
            DecisionStatus.NO_TRADE,
            instrument,
            None,
            0.0,
            regime,
            [],
            None,
            None,
            None,
            [reason],
            decision_id=decision_id,
            market_snapshot_id=f"MS-{decision_id}",
            option_chain_snapshot_id=f"OC-{decision_id}",
            data_source="SCAN_WATCHDOG",
            risk_snapshot=PortfolioRiskSnapshot.blocked(reason),
            chart_snapshot=chart,
            primary_reject_reason=reason,
            rejection_stage="SCAN_SLA_WATCHDOG",
            rejection_severity="BLOCK",
            final_action="NO_TRADE",
            human_explanation=(
                "Market scan watchdog stopped waiting for this symbol. This is a root-cause diagnostic event, "
                "not a normal trading rejection. Fix the blocking stage reported in active_stage_on_timeout."
            ),
            decision_truth=decision_truth.to_dict(),
            scan_health_truth={**scan_health.to_dict(), "decision_health_envelope": envelope_dict},
            decision_intelligence={
                "scan_timeout": True,
                "scan_health_status": scan_health.sla_status,
                "decision_truth": decision_truth.to_dict(),
                "scan_health_truth": {**scan_health.to_dict(), "decision_health_envelope": envelope_dict},
                "trading_core_envelope": {
                    "trading_core_status": envelope_dict.get("trading_core_status"),
                    "safety_status": envelope_dict.get("safety_status"),
                    "advanced_status": envelope_dict.get("advanced_status"),
                    "side_effect_status": envelope_dict.get("side_effect_status"),
                    "trade_eligible": False,
                    "blocking_layer": envelope_dict.get("blocking_layer"),
                    "blocking_reason": envelope_dict.get("blocking_reason"),
                    "elapsed_ms_trading_core": envelope_dict.get("elapsed_ms_trading_core"),
                    "elapsed_ms_total": envelope_dict.get("elapsed_ms_total"),
                    "decision_created_before_timeout": envelope_dict.get("decision_created_before_timeout"),
                },
                "scan_decision_health_envelope": envelope_dict,
                "trading_core_status": envelope_dict.get("trading_core_status"),
                "safety_status": envelope_dict.get("safety_status"),
                "advanced_status": envelope_dict.get("advanced_status"),
                "side_effect_status": envelope_dict.get("side_effect_status"),
                "trade_eligibility_status": envelope_dict.get("trade_eligibility_status"),
                "timeout_visible_stage": envelope_dict.get("timeout_visible_stage"),
                "timeout_real_root_stage": envelope_dict.get("timeout_real_root_stage"),
                "watchdog_triggered": True,
                "timeout_breach_source": scan_health.timeout_breach_source,
                "timeout_breached": scan_health.timeout_breached,
                "active_stage_on_timeout": active_stage,
                "last_completed_stage": diagnostics.get("last_completed_stage", "") if isinstance(diagnostics, dict) else "",
                "completed_stages": diagnostics.get("completed_stages", []) if isinstance(diagnostics, dict) else [],
                "skipped_stages": diagnostics.get("skipped_stages", []) if isinstance(diagnostics, dict) else [],
                "failed_stages": diagnostics.get("failed_stages", []) if isinstance(diagnostics, dict) else [],
                "snapshot_stage_timings_ms": diagnostics.get("stage_timings_ms", {}) if isinstance(diagnostics, dict) else {},
                "decision_latency_summary": {
                    "stage_timings_ms": diagnostics.get("stage_timings_ms", {}) if isinstance(diagnostics, dict) else {},
                    "slowest_stage": diagnostics.get("slowest_stage", active_stage) if isinstance(diagnostics, dict) else active_stage,
                    "slowest_stage_ms": diagnostics.get("slowest_stage_ms", 0.0) if isinstance(diagnostics, dict) else 0.0,
                    "sla_status": "BREACH",
                },
                "data_quality_diagnostics": {"scan_timeout": diagnostics},
                "final_trade_status": "BLOCKED_TIMEOUT",
                "selected_strategy_source": "TIMEOUT_NONE",
                "risk_action_after_timeout": "BLOCK",
                "skipped_heavy_layers": ["all_remaining_layers_after_timeout"],
            },
        )
        self._enqueue_post_decision_lifecycle_event(
            decision,
            self._ids(decision),
            event_type="TIMEOUT_SCAN_HEALTH",
            decision_summary_payload=self._decision_summary_record(decision),
            raw_decision_payload={"status": "TIMEOUT_SCAN_HEALTH", "instrument": instrument, "decision_id": decision_id, "active_stage": active_stage},
            observability_payload={"status": "TIMEOUT_SCAN_HEALTH", "instrument": instrument, "decision_id": decision_id, "active_stage": active_stage, "scan_health_truth": {**scan_health.to_dict(), "decision_health_envelope": envelope_dict}},
            alert_allowed=False,
            source_stage="SCAN_SLA_WATCHDOG",
        )
        return decision

    def _decision_materialized_before_timeout(self, active_stage: str, diagnostics: Dict[str, Any] | None) -> bool:
        """Return True only when timeout happened after a real decision existed.

        The stage tracker has a decision_id as soon as the pipeline starts.  That
        id is not proof that a trade/no-trade decision has been composed.  Treat
        only post-decision/logging/position side-effect stages as materialized so
        watchdog diagnostics do not incorrectly suppress core timeout evidence.
        """
        stage = str(active_stage or "").upper()
        diag = diagnostics or {}
        completed = {str(x or "").upper() for x in (diag.get("completed_stages") or [])}
        materialized_stages = {
            "POST_DECISION_LOGGING_ENQUEUE",
            "POST_DECISION_SUMMARY_QUEUE",
            "POST_DECISION_DONE",
            "DECISION_SUMMARY_LOGGING",
            "DATA_UNSAFE_FAST_FAIL_LOGGING",
            "POSITION_SNAPSHOT_CACHE_READ",
        }
        if stage in materialized_stages:
            return True
        return bool(completed & materialized_stages)

    def _decision_late_timeout_record(self, instrument: str | None, decision: StrategyDecision) -> Dict[str, Any] | None:
        if not instrument:
            return None
        rec = (getattr(self, "_timed_out_symbol_scans", {}) or {}).get(str(instrument))
        if not rec:
            return None
        current_cycle = getattr(self, "_current_cycle_id", None)
        if rec.get("cycle") != current_cycle:
            return None
        # Late real decisions often have a different decision_id from the synthetic
        # timeout record.  Same symbol+cycle is sufficient to mark audit-only; do
        # not drop the record due to ID mismatch.
        return rec

    def _capture_late_decision_after_timeout(self, instrument: str | None, decision: StrategyDecision, reason: str = "SLA_BREACHED_LATE_RESULT") -> None:
        try:
            symbol = str(instrument or getattr(decision, "instrument", "UNKNOWN"))
            decision_intel = getattr(decision, "decision_intelligence", {}) or {}
            latency = decision_intel.get("decision_latency_summary") or {}
            record = {
                "status": "LATE_DECISION_CAPTURED_NON_EXECUTABLE",
                "instrument": symbol,
                "cycle": getattr(self, "_current_cycle_id", None),
                "pipeline_completed_late": True,
                "late_decision_id": getattr(decision, "decision_id", ""),
                "late_decision_status": getattr(getattr(decision, "status", None), "value", getattr(decision, "status", "UNKNOWN")),
                "late_selected_strategy": getattr(getattr(decision, "strategy", None), "name", None) or decision_intel.get("selected_strategy") or getattr(decision, "selected_strategy", None),
                "late_primary_reason": getattr(decision, "primary_reject_reason", ""),
                "late_total_ms": latency.get("total_decision_ms") or latency.get("decision_pipeline_total_ms") or latency.get("total_ms"),
                "late_slowest_stage": latency.get("slowest_stage"),
                "late_slowest_stage_ms": latency.get("slowest_stage_ms"),
                "late_decision_not_trusted_reason": reason,
                "late_decision_audit_only": True,
                "original_timeout_decision_id": ((getattr(self, "_timed_out_symbol_scans", {}) or {}).get(symbol) or {}).get("decision_id", ""),
                "original_timeout_cycle": ((getattr(self, "_timed_out_symbol_scans", {}) or {}).get(symbol) or {}).get("cycle", ""),
                "timestamp": datetime.now().isoformat(),
            }
            self._late_decisions_after_timeout[symbol] = record
            ids = self._ids(decision)
            self._enqueue_post_decision_lifecycle_event(
                decision,
                ids,
                event_type="LATE_DECISION_AUDIT_ONLY",
                decision_summary_payload=record,
                raw_decision_payload=record,
                observability_payload=record,
                late_decision_audit_only=True,
                alert_allowed=False,
                source_stage="LATE_DECISION_AUDIT_ONLY",
                parent_event_id=record.get("original_timeout_decision_id", ""),
            )
        except Exception as exc:
            self._record_post_decision_backpressure({"status": "LATE_DECISION_DROPPED_UNSAFE", "instrument": instrument, "reason": repr(exc), "timestamp": datetime.now().isoformat()})

    def _enqueue_kill_switch_audit(self, allowed: Any, instrument: str | None = None) -> None:
        """Persist kill-switch audit asynchronously; in-memory safety remains immediate."""
        record = {"status": "KILL_SWITCH_AUDIT_QUEUE_ACCEPTED", "instrument": instrument or "SYSTEM", "timestamp": datetime.now().isoformat()}
        try:
            print(json.dumps(record, default=str), flush=True)
        except Exception:
            pass
        def _worker() -> None:
            try:
                self.logs.log("kill_switch", allowed)
                try:
                    print(json.dumps({"status": "KILL_SWITCH_AUDIT_WORK_COMPLETED", "instrument": instrument or "SYSTEM", "timestamp": datetime.now().isoformat()}, default=str), flush=True)
                except Exception:
                    pass
            except Exception as exc:
                try:
                    print(json.dumps({"status": "KILL_SWITCH_AUDIT_WORK_FAILED", "instrument": instrument or "SYSTEM", "reason": repr(exc), "timestamp": datetime.now().isoformat()}, default=str), flush=True)
                except Exception:
                    pass
        try:
            self._post_decision_executor.submit(_worker)
        except Exception as exc:
            try:
                print(json.dumps({"status": "KILL_SWITCH_AUDIT_QUEUE_DROPPED", "instrument": instrument or "SYSTEM", "reason": repr(exc), "timestamp": datetime.now().isoformat()}, default=str), flush=True)
            except Exception:
                pass

    def _enqueue_no_execution_post_decision(self, decision: StrategyDecision, ids: Dict[str, Any]) -> None:
        """Queue compact no-execution lifecycle event without scanner-thread I/O."""
        compact = {
            "schema_version": SCHEMA_VERSION,
            "status": "NO_EXECUTION_POST_DECISION_COMPACT",
            "instrument": getattr(decision, "instrument", ids.get("instrument", "UNKNOWN")),
            "decision_id": ids.get("decision_id", getattr(decision, "decision_id", "")),
            "trade_id": ids.get("trade_id", "NO_TRADE"),
            "decision_status": str(getattr(getattr(decision, "status", ""), "value", getattr(decision, "status", ""))),
            "selected_strategy": getattr(decision, "selected_strategy", None) or "No strategy selected",
            "primary_reject_reason": getattr(decision, "primary_reject_reason", ""),
            "rejection_stage": getattr(decision, "rejection_stage", ""),
            "rejection_severity": getattr(decision, "rejection_severity", ""),
            "final_score": getattr(decision, "final_score", 0.0),
            "timestamp": datetime.now().isoformat(),
        }
        self._enqueue_post_decision_lifecycle_event(
            decision,
            ids,
            event_type="NO_TRADE_DECISION",
            decision_summary_payload=compact,
            raw_decision_payload=compact,
            source_stage="NO_EXECUTION_POST_DECISION",
            alert_allowed=False,
        )


    def _data_unsafe_alert_allowed(self, instrument: str, normalized_reason: str) -> bool:
        cooldown = int(self.settings.get("data.data_unsafe_alert_cooldown_seconds", 300) or 300)
        key = f"{instrument}:{normalized_reason}"
        now = time.time()
        last_sent = float(self._data_unsafe_alert_last_sent.get(key, 0.0) or 0.0)
        if cooldown > 0 and last_sent and (now - last_sent) < cooldown:
            return False
        self._data_unsafe_alert_last_sent[key] = now
        return True

    def _runtime_mode_label(self) -> str:
        try:
            return str(self.settings.get("runtime.mode", self.settings.get("runtime_mode", "UNKNOWN")) or "UNKNOWN").upper()
        except Exception:
            return "UNKNOWN"

    def _enqueue_post_decision_lifecycle_event(
        self,
        decision: StrategyDecision,
        ids: Dict[str, Any],
        *,
        event_type: str,
        decision_summary_payload: Dict[str, Any] | None = None,
        dashboard_payload_hint: Dict[str, Any] | None = None,
        alert_payload_hint: Dict[str, Any] | None = None,
        raw_decision_payload: Dict[str, Any] | None = None,
        data_truth_payload: Dict[str, Any] | None = None,
        risk_payload: Dict[str, Any] | None = None,
        portfolio_risk_payload: Dict[str, Any] | None = None,
        recovery_payload: Dict[str, Any] | None = None,
        observability_payload: Dict[str, Any] | None = None,
        late_decision_audit_only: bool = False,
        alert_allowed: bool = True,
        dashboard_update_allowed: bool = True,
        export_allowed: bool = True,
        source_stage: str = "POST_DECISION_EVENT_BUS",
        parent_event_id: str = "",
    ):
        try:
            attach_truth(decision)
        except Exception:
            pass
        intel = getattr(decision, "decision_intelligence", {}) or {}
        event = DecisionLifecycleEvent.create(
            decision_id=ids.get("decision_id", getattr(decision, "decision_id", "NO_DECISION")),
            cycle_id=str(getattr(self, "_current_cycle_id", "") or ""),
            symbol=str(getattr(decision, "instrument", ids.get("instrument", "UNKNOWN")) or "UNKNOWN"),
            event_type=event_type,
            mode=self._runtime_mode_label(),
            decision_truth=getattr(decision, "decision_truth", None) or intel.get("decision_truth") or {},
            scan_health_truth=getattr(decision, "scan_health_truth", None) or intel.get("scan_health_truth") or {},
            decision_summary_payload=decision_summary_payload or {},
            dashboard_payload_hint=dashboard_payload_hint or {},
            alert_payload_hint=alert_payload_hint or {},
            raw_decision_payload=raw_decision_payload or {},
            data_truth_payload=data_truth_payload or {},
            risk_payload=risk_payload or {},
            portfolio_risk_payload=portfolio_risk_payload or {},
            recovery_payload=recovery_payload or {},
            observability_payload=observability_payload or {},
            late_decision_audit_only=late_decision_audit_only,
            alert_allowed=alert_allowed,
            dashboard_update_allowed=dashboard_update_allowed,
            export_allowed=export_allowed,
            source_stage=source_stage,
            parent_event_id=parent_event_id,
        )
        settings_obj = getattr(self, "settings", None)
        try:
            timeout_ms = int(settings_obj.get("post_decision_event_bus.enqueue_timeout_ms", 5) if settings_obj is not None else 5) or 5
        except Exception:
            timeout_ms = 5

        # Backward-compatible hardening: some unit/diagnostic paths construct an
        # AppOrchestrator via __new__ and only provide the legacy executor.  The
        # production runtime always has PostDecisionEventBus, but the hot-path
        # contract must remain fail-safe even if initialization is partial.
        bus = getattr(self, "_post_decision_event_bus", None)
        if bus is None:
            compact_payload = decision_summary_payload or raw_decision_payload or event.to_dict()
            def _legacy_worker() -> None:
                try:
                    if hasattr(self, "logs"):
                        self.logs.log("decisions", compact_payload)
                except Exception:
                    pass
            try:
                executor = getattr(self, "_post_decision_executor", None)
                if executor is None:
                    raise RuntimeError("post decision bus/executor unavailable")
                executor.submit(_legacy_worker)
                try:
                    intel = getattr(decision, "decision_intelligence", {}) or {}
                    intel["post_decision_event_status"] = "ACCEPTED_LEGACY_EXECUTOR"
                    decision.decision_intelligence = intel
                except Exception:
                    pass
                return None
            except Exception as exc:
                self._record_post_decision_backpressure({
                    "status": "POST_DECISION_QUEUE_ENQUEUE_FAILED",
                    "event_type": event_type,
                    "instrument": getattr(decision, "instrument", "UNKNOWN"),
                    "decision_id": getattr(decision, "decision_id", ""),
                    "reason": repr(exc),
                    "timestamp": datetime.now().isoformat(),
                })
                return None

        result = bus.try_enqueue(event, timeout_ms=timeout_ms)
        try:
            intel = getattr(decision, "decision_intelligence", {}) or {}
            intel["post_decision_event_status"] = "ACCEPTED" if result.accepted else result.reason
            intel["post_decision_enqueue_elapsed_ms"] = result.enqueue_elapsed_ms
            intel["post_decision_queue_size"] = result.queue_size
            intel["post_decision_backpressure"] = result.backpressure
            intel.update(bus.metrics())
            hub = getattr(self, "_async_publisher_hub", None)
            if hub is not None:
                intel.update(hub.metrics())
            decision.decision_intelligence = intel
        except Exception:
            pass
        if not result.accepted:
            self._record_post_decision_backpressure({
                "status": "POST_DECISION_EVENT_REJECTED",
                "event_type": event_type,
                "instrument": getattr(decision, "instrument", "UNKNOWN"),
                "decision_id": getattr(decision, "decision_id", ""),
                **result.to_dict(),
                "timestamp": datetime.now().isoformat(),
            })
        return result

    def _record_post_decision_backpressure(self, record: Dict[str, Any]) -> None:
        try:
            if hasattr(self, "logs"):
                self.logs.log("system_health", record)
        except Exception:
            pass

    def _handle_post_decision_lifecycle_event(self, event: DecisionLifecycleEvent) -> None:
        payload = event.to_dict()
        hub = getattr(self, "_async_publisher_hub", None)
        summary = dict(payload.get("decision_summary_payload") or {})
        if summary:
            summary.setdefault("post_decision_event_type", event.event_type)
            summary.setdefault("post_decision_event_status", "WORKER_PROCESSING")
            summary.setdefault("post_decision_event_id", event.event_id)
            summary.setdefault("decision_truth", payload.get("decision_truth") or {})
            summary.setdefault("scan_health_truth", payload.get("scan_health_truth") or {})
            self.logs.log("decisions", summary)
            self.logs.log("decision_summary", summary)
        replay_pointer = self._compact_replay_pointer_from_post_decision_event(event, payload)
        if hub is not None:
            hub.publish("replay", replay_pointer, timeout_ms=0)
            hub.publish("audit", {**replay_pointer, "audit_event_type": "POST_DECISION_COMPACT_AUDIT"}, timeout_ms=0)
        else:
            self.logs.log("replay_events", replay_pointer)
            self.logs.log("decision_audit", {**replay_pointer, "audit_event_type": "POST_DECISION_COMPACT_AUDIT"})
        raw_payload = dict(payload.get("raw_decision_payload") or {})
        if raw_payload:
            raw_payload.setdefault("post_decision_event_type", event.event_type)
            self.logs.log("decision_raw", raw_payload)
        data_truth = dict(payload.get("data_truth_payload") or {})
        if data_truth:
            data_truth.setdefault("post_decision_event_type", event.event_type)
            self.logs.log("data_truth", data_truth)
        recovery = dict(payload.get("recovery_payload") or {})
        if recovery:
            recovery.setdefault("post_decision_event_type", event.event_type)
            self.logs.log("data_feed_recovery", recovery)
        risk = dict(payload.get("risk_payload") or {})
        if risk:
            risk.setdefault("post_decision_event_type", event.event_type)
            self.logs.log("risk", risk)
        portfolio_risk = dict(payload.get("portfolio_risk_payload") or {})
        if portfolio_risk:
            portfolio_risk.setdefault("post_decision_event_type", event.event_type)
            self.logs.log("portfolio_risk", portfolio_risk)
        observability = dict(payload.get("observability_payload") or {})
        if observability:
            observability.setdefault("post_decision_event_type", event.event_type)
            self.logs.log("scan_performance", observability)
        alert_hint = dict(payload.get("alert_payload_hint") or {})
        if payload.get("alert_allowed") and alert_hint:
            alert_hint.setdefault("decision_id", event.decision_id)
            if hub is not None:
                hub.publish("alert", alert_hint, timeout_ms=0)
            else:
                self._publish_alert_payload(alert_hint)
        dashboard_hint = dict(payload.get("dashboard_payload_hint") or {})
        if payload.get("dashboard_update_allowed") and dashboard_hint:
            dashboard_hint.setdefault("post_decision_event_type", event.event_type)
            if hub is not None:
                hub.publish("dashboard", dashboard_hint, timeout_ms=0)
            else:
                self.logs.log("dashboard_events", dashboard_hint)

    def _compact_replay_pointer_from_post_decision_event(self, event: DecisionLifecycleEvent, payload: Dict[str, Any]) -> Dict[str, Any]:
        truth = dict(payload.get("decision_truth") or {})
        envelope = truth.get("decision_snapshot_envelope") or truth.get("snapshot_envelope") or {}
        if not isinstance(envelope, dict):
            envelope = {}
        snapshot_id = (
            envelope.get("snapshot_id")
            or truth.get("snapshot_id")
            or (payload.get("decision_summary_payload") or {}).get("snapshot_id")
            or (payload.get("raw_decision_payload") or {}).get("snapshot_id")
            or ""
        )
        return {
            "schema_version": "compact_replay_pointer.v1",
            "event_id": event.event_id,
            "event_type": event.event_type,
            "decision_id": event.decision_id,
            "snapshot_id": snapshot_id,
            "symbol": event.symbol,
            "cycle_id": event.cycle_id,
            "mode": event.mode,
            "created_at": event.created_at,
            "source_stage": event.source_stage,
            "state_versions": dict(envelope.get("state_versions") or {}),
            "reason_codes": list(envelope.get("reason_codes") or []),
            "readiness_state": envelope.get("readiness_state", ""),
            "trade_eligible": bool(envelope.get("trade_eligible", False)),
            "analysis_available": bool(envelope.get("analysis_available", True)),
            "valid_until_monotonic": envelope.get("valid_until_monotonic", ""),
            "hot_path_full_snapshot_serialized": False,
            "full_replay_materialization": "ASYNC_COLD_PATH",
            "trade_hot_path": False,
        }
    def run_once(self, instrument: str | None = None):
        self._set_symbol_stage(instrument, "RUN_ONCE_ENTERED")
        if bool(self.settings.get("auto_context_update.run_before_cycle", False)):
            self._set_symbol_stage(instrument, "EXTERNAL_CONTEXT_BEFORE_CYCLE")
            context_result = self.external_context_updater.refresh_if_due(force=False, reason="before_trading_cycle")
            if not context_result.skipped:
                self.logs.log("external_context_update", context_result.to_dict())
        self._set_symbol_stage(instrument, "MANUAL_COMMAND_CHECK")
        manual_result = self._apply_manual_command_if_any()
        if manual_result:
            self.logs.log("manual_control", manual_result)

        self._set_symbol_stage(instrument, "RECOVERY_RUNTIME_CHECK")
        runtime = self.recovery.runtime_check()
        self._set_symbol_stage(instrument, "RECOVERY_LOG_WRITE")
        try:
            if bool(self.settings.get("logging.recovery_log_async", True)) and hasattr(self.logs, "log_async"):
                self.logs.log_async("recovery", runtime)
            else:
                self.logs.log("recovery", runtime)
        except Exception as exc:
            self._record_post_decision_backpressure({
                "status": "RECOVERY_LOG_WRITE_SKIPPED_NON_BLOCKING",
                "instrument": instrument or "SYSTEM",
                "reason": repr(exc),
                "timestamp": datetime.now().isoformat(),
            })
        self._set_symbol_stage(instrument, "KILL_SWITCH_ASSERT")
        allowed = self.kill_switch.assert_trading_allowed()
        self._enqueue_kill_switch_audit(allowed, instrument)
        if not allowed.approved:
            self.logs.log("alerts", self.alerts.emit("WARN", "KILL_SWITCH", allowed.reason).__dict__)
            blocked = {"schema_version": SCHEMA_VERSION, "decision_id": "NO_DECISION", "trade_id": "NO_TRADE", "snapshot_id": allowed.event_id, "status": "BLOCKED", "reason": allowed.reason, "action": allowed.action}
            self.logs.log("decision_summary", blocked)
            return blocked

        self._set_symbol_stage(instrument, "DECISION_PIPELINE_RUN_ONCE")
        stage_sink = (lambda event, _inst=instrument: self._record_stage_event(_inst, event)) if instrument else None
        self.pipeline.current_scan_cycle_id = getattr(self, "_current_cycle_id", None)
        deadline_context = ScanDeadlineContext.from_timeout_seconds(
            cycle_id=str(getattr(self, "_current_cycle_id", "") or ""),
            symbol=str(instrument or "UNKNOWN"),
            timeout_seconds=float(self.settings.get("runtime.max_symbol_scan_seconds", 8) or 8),
        )
        decision = self.pipeline.run_once(instrument=instrument, stage_event_sink=stage_sink, deadline_context=deadline_context)
        attach_truth(decision)
        if self._decision_late_timeout_record(instrument, decision):
            self._capture_late_decision_after_timeout(instrument, decision)
            return decision
        self._set_symbol_stage(instrument, "POSITION_SNAPSHOT_CACHE_READ")
        self._enqueue_open_position_management(decision)
        ids = self._ids(decision)
        if self._is_data_unsafe_fast_fail_decision(decision):
            self._set_symbol_stage(instrument, "DATA_UNSAFE_FAST_FAIL_LOGGING")
            self._log_data_unsafe_fast_fail_decision(decision, ids)
            return decision
        if (
            not getattr(decision, "execution_plan", None)
            and bool(self.settings.get("post_decision_side_effects.async_no_execution", True))
        ):
            self._set_symbol_stage(instrument, "POST_DECISION_SUMMARY_QUEUE")
            self._enqueue_no_execution_post_decision(decision, ids)
            self._set_symbol_stage(instrument, "POST_DECISION_DONE")
            return decision
        # Stable human-readable logs.
        summary = self._decision_summary_record(decision)
        self._set_symbol_stage(instrument, "DECISION_SUMMARY_LOGGING")
        self.logs.log("decisions", summary)
        self.logs.log("decision_summary", summary)
        self._log_jsonl("decision_raw", decision)
        self._publish_unified_truth(decision, stage="POST_DECISION")

        self.logs.log("chart_intelligence", self._with_ids(decision.chart_snapshot, ids))
        vol_payload = ((getattr(decision.chart_snapshot, "metadata", {}) or {}).get("volatility_intelligence", {}) if getattr(decision, "chart_snapshot", None) else {})
        if vol_payload:
            self.logs.log("volatility_intelligence", {**ids, **vol_payload})
            for surface in (vol_payload.get("surfaces") or [])[:10]:
                self.logs.log("volatility_surface", {**ids, "instrument": decision.instrument, **surface})
            if vol_payload.get("skew"):
                self.logs.log("volatility_skew", {**ids, **vol_payload.get("skew", {})})
            if vol_payload.get("term_structure"):
                self.logs.log("volatility_term_structure", {**ids, **vol_payload.get("term_structure", {})})
        self._log_mtf_candles_for_dashboard(decision, ids)
        prediction_payload = ((getattr(decision.chart_snapshot, "metadata", {}) or {}).get("market_prediction", {}) if getattr(decision, "chart_snapshot", None) else {})
        if prediction_payload:
            self.logs.log("market_prediction", self._with_ids(prediction_payload, ids))
            if prediction_payload.get("trade_permission_impact") in {"BLOCK_NO_TRADE", "WAIT_FOR_CONFIRMATION"}:
                self.logs.log("prediction_risk", self._with_ids({
                    "event_type": "PREDICTION_TRADE_FILTER",
                    "instrument": decision.instrument,
                    "trade_permission_impact": prediction_payload.get("trade_permission_impact"),
                    "entry_quality_grade": prediction_payload.get("entry_quality_grade"),
                    "fakeout_risk": prediction_payload.get("fakeout_risk"),
                    "no_trade_risk": prediction_payload.get("no_trade_risk"),
                    "premium_decay_risk": prediction_payload.get("premium_decay_risk"),
                    "simple_action": prediction_payload.get("simple_action"),
                }, ids))
        for chart_event in self.chart_event_monitor.evaluate(decision):
            self.logs.log("chart_events", chart_event)
            self.chart_event_store.record(chart_event)
            if chart_event.get("alert"):
                alert_record = self.alerts.emit(
                    chart_event.get("severity", "WARNING"),
                    "CHART_INTELLIGENCE",
                    chart_event.get("message", "Chart intelligence update"),
                    decision_id=chart_event.get("decision_id", decision.decision_id),
                    trade_id=chart_event.get("trade_id", "NO_TRADE"),
                    snapshot_id=chart_event.get("snapshot_id", decision.market_snapshot_id),
                    metadata={
                        "event_id": chart_event.get("event_id"),
                        "event_type": chart_event.get("event_type"),
                        "instrument": chart_event.get("instrument"),
                        "final_direction": chart_event.get("final_direction"),
                        "chart_score": chart_event.get("chart_score"),
                        "primary_pattern": chart_event.get("primary_pattern"),
                        "smc_hard_reject_flag": chart_event.get("smc_hard_reject_flag"),
                    },
                )
                self.logs.log("alerts", alert_record.__dict__)
        if getattr(decision, "professional_context", None):
            self.logs.log("professional_context", self._professional_context_summary(decision))
            self._log_jsonl("professional_context_raw", decision.professional_context, ids)
            self._log_premarket_once(decision, ids)
        risk_payload = self._with_ids(decision.risk_snapshot, ids)
        self.logs.log("risk", risk_payload)
        self.logs.log("portfolio_risk", risk_payload)
        for row in (getattr(decision.risk_snapshot, "exposure_rows", []) or []):
            self.logs.log("portfolio_exposure", {**ids, "timestamp": decision.timestamp.isoformat(), "instrument": decision.instrument, **(row if isinstance(row, dict) else to_flat_dict(row))})
        for row in (getattr(decision.risk_snapshot, "scenario_rows", []) or []):
            self.logs.log("portfolio_stress", {**ids, "timestamp": decision.timestamp.isoformat(), "instrument": decision.instrument, **(row if isinstance(row, dict) else to_flat_dict(row))})
        if getattr(decision, "decision_intelligence", None):
            self.logs.log("decision_intelligence", {**ids, "timestamp": decision.timestamp.isoformat(), "instrument": decision.instrument, **decision.decision_intelligence})
        ai_payload = ((getattr(decision.chart_snapshot, "metadata", {}) or {}).get("ai_shadow", {}) if getattr(decision, "chart_snapshot", None) else {})
        if ai_payload:
            self.logs.log("ai_shadow", {**ids, "timestamp": decision.timestamp.isoformat(), "instrument": decision.instrument, **ai_payload})
            feature = ai_payload.get("feature_snapshot") or {}
            if feature:
                self.logs.log("ai_feature_store", {**ids, "timestamp": decision.timestamp.isoformat(), "instrument": decision.instrument, **feature})
        for ai_candidate in (((getattr(decision.chart_snapshot, "metadata", {}) or {}).get("ai_shadow_candidates", []) if getattr(decision, "chart_snapshot", None) else []) or [])[:12]:
            self.logs.log("ai_shadow", {**ids, "timestamp": decision.timestamp.isoformat(), "instrument": decision.instrument, **ai_candidate})
        if decision.strike_selection:
            self.logs.log("strike_selection", self._with_ids(decision.strike_selection, ids))
        if decision.risk_reward:
            self.logs.log("risk_reward", self._with_ids(decision.risk_reward, ids))
            scenario_report = getattr(decision.risk_reward, "scenario_report", {}) or {}
            if scenario_report:
                self.logs.log("quant_scenario", {**ids, "timestamp": decision.timestamp.isoformat(), **scenario_report})
                for sample in (scenario_report.get("scenario_samples") or [])[:21]:
                    self.logs.log("scenario_payoff", {**ids, "instrument": decision.instrument, "strategy": decision.selected_strategy, **sample})

        for row in self._candidate_records(decision):
            self.logs.log("trade_candidates", row)

        if decision.execution_plan:
            # Always resolve exact broker symbols and dynamic lot sizes before any
            # supervisor, capital gate, paper fill or live order path. Static
            # config lot sizes are not trusted for execution.
            resolution = self.broker.resolve_plan(decision.execution_plan) if hasattr(self.broker, "resolve_plan") else {"status": "SKIPPED", "reason": "Broker resolver unavailable"}
            self.logs.log("symbol_resolution", {**ids, **(resolution if isinstance(resolution, dict) else {"status": str(resolution)})})
            if isinstance(resolution, dict) and resolution.get("status") != "RESOLVED":
                reason = resolution.get("reason") or "BROKER_SYMBOL_OR_LOT_RESOLUTION_FAILED"
                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": reason, "rejection_stage": "SYMBOL_AND_LOT_RESOLUTION", "rejection_severity": "HIGH", "reason": reason, "reasons": [reason], "diagnostics": resolution}
                self.logs.log("executions", no_exec)
                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "SYMBOL_AND_LOT_RESOLUTION", "primary_reject_reason": reason, "reject_reason": reason})
                self.logs.log("alerts", self.alerts.emit("WARN", "SYMBOL_AND_LOT_RESOLUTION", str(reason), decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=resolution).__dict__)
                return decision
            lot_precheck = self.lot_size_guard.validate_plan(decision.execution_plan)
            self.logs.log("lot_size_validation", {**ids, **lot_precheck.to_dict()})
            if not lot_precheck.approved:
                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": lot_precheck.reason_code, "rejection_stage": "LOT_SIZE_VALIDATION", "rejection_severity": "HIGH", "reason": lot_precheck.reason_message, "reasons": [lot_precheck.reason_message], "lot_size_validation": lot_precheck.to_dict()}
                self.logs.log("executions", no_exec)
                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "LOT_SIZE_VALIDATION", "primary_reject_reason": lot_precheck.reason_code, "reject_reason": lot_precheck.reason_message})
                self.logs.log("alerts", self.alerts.emit("WARN", "LOT_SIZE_VALIDATION", lot_precheck.reason_message, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=lot_precheck.to_dict()).__dict__)
                return decision

            data_truth_pre = self.data_truth_engine.evaluate_execution_plan(plan=decision.execution_plan, broker=self.broker)
            self.logs.log("data_truth", {**ids, **data_truth_pre.to_dict()})
            for leg_truth in data_truth_pre.legs:
                self.logs.log("data_truth_legs", {**ids, **leg_truth.to_dict()})
            self._publish_unified_truth(decision, stage="PRE_EXECUTION_DATA_TRUTH", data_truth=data_truth_pre)
            self.data_truth_kill_switch.apply(data_truth_pre, self.kill_switch)
            if not data_truth_pre.approved:
                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "DATA_TRUTH_BLOCKED", "rejection_stage": "INSTITUTIONAL_DATA_TRUTH", "rejection_severity": "HIGH", "reason": data_truth_pre.reason, "reasons": data_truth_pre.reasons, "data_truth_score": data_truth_pre.data_truth_score, "data_reliability": data_truth_pre.reliability, "diagnostics": data_truth_pre.to_dict()}
                self.logs.log("executions", no_exec)
                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "INSTITUTIONAL_DATA_TRUTH", "primary_reject_reason": data_truth_pre.reason, "reject_reason": data_truth_pre.reason, "data_truth_score": data_truth_pre.data_truth_score})
                self.logs.log("alerts", self.alerts.emit("WARN", "DATA_TRUTH_BLOCKED", data_truth_pre.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=data_truth_pre.to_dict()).__dict__)
                return decision

            pos_plan = self.position_supervisor.evaluate_plan(decision.execution_plan)
            self.logs.log("position_supervisor", self._with_ids(pos_plan, ids))
            order_health = self.order_supervisor.evaluate(decision_id=decision.decision_id)
            self.logs.log("order_supervisor", self._with_ids(order_health, ids))
            if not pos_plan.approved or not order_health.approved:
                reason = "; ".join(pos_plan.reasons + order_health.reasons)
                self.logs.log("alerts", self.alerts.emit("FATAL", "SUPERVISOR", reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id).__dict__)
                self.kill_switch.pause_trading(reason, source="SUPERVISOR")
                self.logs.log("executions", {**ids, "status": "BLOCKED_BY_SUPERVISOR", "reason": reason, "no_execution_reason": "SUPERVISOR_REJECTED"})
            else:
                readiness = self.live_readiness_checker.evaluate_plan(decision.execution_plan)
                self.logs.log("live_readiness", self._with_ids(readiness, ids))
                if not readiness.approved:
                    self.logs.log("executions", {**ids, "status": "BLOCKED_BY_LIVE_READINESS", "no_execution_reason": "LIVE_READINESS_FAILED", "reasons": readiness.reasons, "warnings": readiness.warnings})
                    self.logs.log("alerts", self.alerts.emit("ERROR", "LIVE_READINESS", "; ".join(readiness.reasons), decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id).__dict__)
                else:
                    open_positions_for_gate = self.position_tracker.load_open_positions()
                    gate = self.pre_execution_position_gate.evaluate(decision.execution_plan, open_positions_for_gate)
                    gate_record = {**ids, **gate.to_dict()}
                    self.logs.log("duplicate_trade_guard", gate_record)
                    if not gate.approved:
                        no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": gate.reason, "rejection_stage": "PRE_EXECUTION_POSITION_GATE", "rejection_severity": gate.severity, "trade_signature": gate.trade_signature, "exposure_signature": gate.exposure_signature, "matched_trade_id": gate.matched_trade_id, "reasons": [gate.reason], "diagnostics": gate.diagnostics}
                        self.logs.log("executions", no_exec)
                        self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "PRE_EXECUTION_POSITION_GATE", "primary_reject_reason": gate.reason, "secondary_reject_reasons": [], "reject_reason": gate.reason, "trade_signature": gate.trade_signature, "matched_trade_id": gate.matched_trade_id})
                        self.logs.log("alerts", self.alerts.emit("WARN", "DUPLICATE_TRADE_GUARD", gate.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=gate.to_dict()).__dict__)
                    else:
                        capital_decision = self.unified_capital_gate.evaluate(decision.execution_plan)
                        capital_event = self.capital_event_publisher.build_event(capital_decision, decision.decision_id)
                        self.logs.log("capital_events", {**ids, **capital_event})
                        if not capital_decision.approved and str(capital_decision.status.value if hasattr(capital_decision.status, "value") else capital_decision.status) != "BYPASSED":
                            no_exec = {
                                **ids,
                                "status": "NO_EXECUTION",
                                "no_execution_reason": capital_decision.reason_code or "CAPITAL_REJECTED",
                                "rejection_stage": "UNIFIED_CAPITAL_GATE",
                                "rejection_severity": "HIGH",
                                "reason_type": "CAPITAL_REJECTED",
                                "reason_code": capital_decision.reason_code,
                                "reason": capital_decision.user_friendly_message or capital_decision.reason_message,
                                "required_capital": capital_decision.required_capital,
                                "allowed_capital_per_trade": capital_decision.allowed_capital_per_trade,
                                "available_capital": capital_decision.available_capital,
                                "configured_capital": capital_decision.configured_capital,
                                "mode": capital_decision.mode,
                                "symbol": capital_decision.symbol,
                                "reasons": [capital_decision.user_friendly_message or capital_decision.reason_message],
                            }
                            self.logs.log("executions", no_exec)
                            self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "UNIFIED_CAPITAL_GATE", "primary_reject_reason": capital_decision.reason_code, "secondary_reject_reasons": [], "reject_reason": capital_decision.user_friendly_message, "required_capital": capital_decision.required_capital, "allowed_capital_per_trade": capital_decision.allowed_capital_per_trade, "available_capital": capital_decision.available_capital})
                            self.logs.log("alerts", self.alerts.emit("WARN", "CAPITAL_REJECTED", capital_decision.user_friendly_message or capital_decision.reason_message, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=capital_decision.to_dict()).__dict__)
                        else:
                            executable_plan = self.unified_capital_gate.resize_plan_if_needed(decision.execution_plan, capital_decision)
                            capital_consistency = self.capital_consistency_guard.evaluate(decision.execution_plan, executable_plan, capital_decision)
                            self.logs.log("capital_consistency", {**ids, "stage": "POST_CAPITAL_RESIZE", **capital_consistency.to_dict()})
                            if not capital_consistency.approved:
                                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": capital_consistency.reason, "rejection_stage": "CAPITAL_CONSISTENCY_GUARD", "rejection_severity": "CRITICAL", "reason": capital_consistency.reason, "reasons": capital_consistency.reasons, "diagnostics": capital_consistency.diagnostics}
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "CAPITAL_CONSISTENCY_GUARD", "primary_reject_reason": capital_consistency.reason, "reject_reason": capital_consistency.reason})
                                self.logs.log("alerts", self.alerts.emit("ERROR", "CAPITAL_CONSISTENCY_GUARD", capital_consistency.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=capital_consistency.to_dict()).__dict__)
                                return decision
                            lot_final = self.lot_size_guard.validate_plan(executable_plan)
                            self.logs.log("lot_size_validation", {**ids, "stage": "POST_CAPITAL_RESIZE", **lot_final.to_dict()})
                            if not lot_final.approved:
                                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": lot_final.reason_code, "rejection_stage": "POST_CAPITAL_LOT_SIZE_VALIDATION", "rejection_severity": "HIGH", "reason": lot_final.reason_message, "reasons": [lot_final.reason_message], "lot_size_validation": lot_final.to_dict()}
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "POST_CAPITAL_LOT_SIZE_VALIDATION", "primary_reject_reason": lot_final.reason_code, "reject_reason": lot_final.reason_message})
                                self.logs.log("alerts", self.alerts.emit("WARN", "POST_CAPITAL_LOT_SIZE_VALIDATION", lot_final.reason_message, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=lot_final.to_dict()).__dict__)
                                return decision
                            data_truth_final = self.data_truth_engine.evaluate_execution_plan(plan=executable_plan, broker=self.broker)
                            self.logs.log("data_truth", {**ids, "stage": "POST_CAPITAL_RESIZE", **data_truth_final.to_dict()})
                            for leg_truth in data_truth_final.legs:
                                self.logs.log("data_truth_legs", {**ids, "stage": "POST_CAPITAL_RESIZE", **leg_truth.to_dict()})
                            unified_truth_gate = self._publish_unified_truth(decision, stage="POST_CAPITAL_DATA_TRUTH", data_truth=data_truth_final, capital_decision=capital_decision)
                            self.data_truth_kill_switch.apply(data_truth_final, self.kill_switch)
                            if not data_truth_final.approved:
                                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "DATA_TRUTH_BLOCKED_POST_CAPITAL", "rejection_stage": "POST_CAPITAL_DATA_TRUTH", "rejection_severity": "HIGH", "reason": data_truth_final.reason, "reasons": data_truth_final.reasons, "data_truth_score": data_truth_final.data_truth_score, "data_reliability": data_truth_final.reliability, "diagnostics": data_truth_final.to_dict()}
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "POST_CAPITAL_DATA_TRUTH", "primary_reject_reason": data_truth_final.reason, "reject_reason": data_truth_final.reason, "data_truth_score": data_truth_final.data_truth_score})
                                self.logs.log("alerts", self.alerts.emit("WARN", "POST_CAPITAL_DATA_TRUTH", data_truth_final.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=data_truth_final.to_dict()).__dict__)
                                return decision

                            # v11.28.54 Hard Enforcement Mode: after specialist gates have
                            # produced live data-truth and capital decisions, but before any
                            # confirmation/governance/order routing, fail closed if critical
                            # unified truth is missing, stale, partial or privately/fallback built.
                            truth_hard_gate = self.unified_truth_hard_enforcer.publish_pre_order(
                                self.logs,
                                decision=decision,
                                data_truth=data_truth_final,
                                capital_decision=capital_decision,
                                executable_plan=executable_plan,
                                stage="PRE_ORDER_HARD_ENFORCEMENT",
                                mode=str(getattr(executable_plan.mode, "value", executable_plan.mode)),
                            )
                            if self.unified_truth_hard_enforcer.should_block_execution(truth_hard_gate):
                                no_exec = {
                                    **ids,
                                    "status": "NO_EXECUTION",
                                    "no_execution_reason": "UNIFIED_TRUTH_HARD_ENFORCEMENT_BLOCK",
                                    "rejection_stage": "UNIFIED_TRUTH_HARD_ENFORCEMENT",
                                    "rejection_severity": "CRITICAL",
                                    "reason": truth_hard_gate.reason,
                                    "reasons": [truth_hard_gate.reason],
                                    "truth_id": truth_hard_gate.truth_id,
                                    "unified_truth_score": truth_hard_gate.score,
                                    "blocked_layers": truth_hard_gate.blocked_layers,
                                    "warning_layers": truth_hard_gate.warning_layers,
                                    "missing_layers": truth_hard_gate.missing_layers,
                                }
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "UNIFIED_TRUTH_HARD_ENFORCEMENT", "primary_reject_reason": truth_hard_gate.reason, "reject_reason": truth_hard_gate.reason, "truth_id": truth_hard_gate.truth_id})
                                self.logs.log("alerts", self.alerts.emit("ERROR", "UNIFIED_TRUTH_HARD_ENFORCEMENT_BLOCK", truth_hard_gate.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=truth_hard_gate.to_dict()).__dict__)
                                return decision

                            self_gov = self.self_governance_engine.evaluate(
                                decision=decision,
                                plan=executable_plan,
                                mode=str(getattr(executable_plan.mode, "value", executable_plan.mode)),
                                context={
                                    "data_truth_score": data_truth_final.data_truth_score,
                                    "data_truth_status": data_truth_final.status,
                                    "portfolio_heat_pct": getattr(decision.risk_snapshot, "portfolio_heat_pct", 0.0),
                                    "execution_quality_score": getattr(getattr(self.exec_router, "last_quality_report", None), "execution_quality_score", 80.0),
                                },
                            )
                            self.logs.log("self_governance", {**ids, **self_gov.to_dict()})
                            for signal in self_gov.signals:
                                self.logs.log("self_governance_signals", {**ids, **signal.to_dict(), "system_mode": self_gov.system_mode})
                            if not self_gov.approved:
                                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "SELF_GOVERNANCE_BLOCK", "rejection_stage": "SELF_GOVERNANCE", "rejection_severity": "CRITICAL", "reason": self_gov.reason, "reasons": [self_gov.reason], "system_mode": self_gov.system_mode, "trade_permission": self_gov.trade_permission}
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "SELF_GOVERNANCE", "primary_reject_reason": self_gov.system_mode, "reject_reason": self_gov.reason})
                                self.logs.log("alerts", self.alerts.emit("ERROR", "SELF_GOVERNANCE_BLOCK", self_gov.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=self_gov.to_dict()).__dict__)
                                return decision
                            if self_gov.size_multiplier < 0.999 and self_gov.trade_permission in {"ALLOW_REDUCED_SIZE", "ALLOW_WITH_WARNINGS", "ALLOW_A_GRADE_ONLY"}:
                                reduced_plan = self.self_governance_engine.apply_size_multiplier(executable_plan, self_gov.size_multiplier)
                                if reduced_plan is not executable_plan:
                                    executable_plan = reduced_plan
                                    self.logs.log("self_governance", {**ids, "timestamp": datetime.now().isoformat(), "status": "SIZE_MULTIPLIER_APPLIED", "system_mode": self_gov.system_mode, "size_multiplier": self_gov.size_multiplier, "trade_permission": self_gov.trade_permission, "reason": "Reduced lot-safe quantity using self-governance defensive/caution throttle."})
                                    lot_after_self = self.lot_size_guard.validate_plan(executable_plan)
                                    self.logs.log("lot_size_validation", {**ids, "stage": "POST_SELF_GOVERNANCE_RESIZE", **lot_after_self.to_dict()})
                                    if not lot_after_self.approved:
                                        no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": lot_after_self.reason_code, "rejection_stage": "POST_SELF_GOVERNANCE_LOT_SIZE_VALIDATION", "rejection_severity": "HIGH", "reason": lot_after_self.reason_message, "reasons": [lot_after_self.reason_message]}
                                        self.logs.log("executions", no_exec)
                                        return decision

                            restricted_live_report = None
                            if self._is_live_execution_plan(executable_plan):
                                restricted_live_report = self._evaluate_runtime_restricted_live_dry_run(
                                    decision=decision,
                                    plan=executable_plan,
                                    ids=ids,
                                    data_truth_safe=bool(getattr(data_truth_final, "approved", False)),
                                    capital_truth_safe=bool(getattr(capital_decision, "approved", False) or str(getattr(getattr(capital_decision, "status", ""), "value", getattr(capital_decision, "status", ""))) == "BYPASSED"),
                                )
                                if not getattr(restricted_live_report, "approved", False):
                                    reason = "; ".join(getattr(restricted_live_report, "block_codes", []) or ["RESTRICTED_DRY_RUN_NOT_APPROVED"])
                                    no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "RESTRICTED_DRY_RUN_NOT_APPROVED", "rejection_stage": "RESTRICTED_LIVE_DRY_RUN", "rejection_severity": "CRITICAL", "reason": reason, "reasons": getattr(restricted_live_report, "block_codes", []) or [reason], "restricted_dry_run_status": getattr(restricted_live_report, "status", "UNKNOWN"), "broker_truth_status": getattr(restricted_live_report, "broker_truth_status", "UNKNOWN"), "order_preview_status": "READY" if getattr(restricted_live_report, "order_count", 0) else "MISSING", "protection_preview_status": getattr(restricted_live_report, "protection_plan_status", "UNKNOWN")}
                                    self.logs.log("executions", no_exec)
                                    self.logs.log("controlled_live", {**ids, "controlled_live_status": "CONTROLLED_LIVE_BLOCKED", "controlled_live_block_codes": ["RESTRICTED_DRY_RUN_NOT_APPROVED"], "real_order_placement_status": "NOT_CALLED"})
                                    self.logs.log("alerts", self.alerts.emit("ERROR", "RESTRICTED_LIVE_DRY_RUN_BLOCK", reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=(restricted_live_report.to_dict() if hasattr(restricted_live_report, "to_dict") else {})).__dict__)
                                    return decision

                            confirmation = self.telegram_confirmation.request_approval(decision, executable_plan, capital_decision)
                            confirmation_record = {**ids, **confirmation.to_dict()}
                            self.logs.log("telegram_trade_confirmations", confirmation_record)
                            if not confirmation.approved:
                                no_exec = {
                                    **ids,
                                    "status": "NO_EXECUTION",
                                    "no_execution_reason": confirmation.status,
                                    "rejection_stage": "TELEGRAM_TRADE_CONFIRMATION",
                                    "rejection_severity": "HIGH",
                                    "reason": confirmation.reason,
                                    "reasons": [confirmation.reason],
                                    "telegram_confirmation_status": confirmation.status,
                                    "telegram_response": confirmation.response_text,
                                }
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "TELEGRAM_TRADE_CONFIRMATION", "primary_reject_reason": confirmation.status, "secondary_reject_reasons": [], "reject_reason": confirmation.reason})
                                self.logs.log("alerts", self.alerts.emit("WARNING", "TRADE_CONFIRMATION_REJECTED", confirmation.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=confirmation.to_dict()).__dict__)
                                return decision
                            # Revalidate live data truth after human/Telegram confirmation.
                            # The approval may arrive many seconds after the preview; a valid approval
                            # cannot execute against changed/stale quotes without a fresh broker truth pass.
                            confirmation_data_truth = self.data_truth_engine.evaluate_execution_plan(plan=executable_plan, broker=self.broker)
                            self.logs.log("data_truth", {**ids, "stage": "POST_CONFIRMATION_REVALIDATION", **confirmation_data_truth.to_dict()})
                            self.data_truth_kill_switch.apply(confirmation_data_truth, self.kill_switch)
                            if not confirmation_data_truth.approved:
                                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "POST_CONFIRMATION_DATA_TRUTH_BLOCK", "rejection_stage": "POST_CONFIRMATION_REVALIDATION", "rejection_severity": "CRITICAL", "reason": confirmation_data_truth.reason, "reasons": confirmation_data_truth.reasons, "data_truth_score": confirmation_data_truth.data_truth_score, "data_reliability": confirmation_data_truth.reliability, "diagnostics": confirmation_data_truth.to_dict()}
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "POST_CONFIRMATION_REVALIDATION", "primary_reject_reason": confirmation_data_truth.reason, "reject_reason": confirmation_data_truth.reason})
                                self.logs.log("alerts", self.alerts.emit("ERROR", "POST_CONFIRMATION_DATA_TRUTH_BLOCK", confirmation_data_truth.reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=confirmation_data_truth.to_dict()).__dict__)
                                return decision

                            if self._is_live_execution_plan(executable_plan):
                                controlled_report = self._evaluate_runtime_controlled_live_gate(
                                    decision=decision,
                                    plan=executable_plan,
                                    ids=ids,
                                    restricted_live_report=restricted_live_report,
                                    confirmation=confirmation,
                                    capital_decision=capital_decision,
                                    post_confirmation_data_truth=confirmation_data_truth,
                                )
                                if not getattr(controlled_report, "approved", False):
                                    reason = "; ".join(getattr(controlled_report, "block_codes", []) or ["CONTROLLED_LIVE_BLOCKED"])
                                    no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "CONTROLLED_LIVE_BLOCKED", "rejection_stage": "CONTROLLED_LIVE_ENABLEMENT", "rejection_severity": "CRITICAL", "reason": reason, "reasons": getattr(controlled_report, "block_codes", []) or [reason], "controlled_live_status": getattr(controlled_report, "status", "UNKNOWN"), "manual_approval_status": getattr(controlled_report, "manual_approval_status", "UNKNOWN"), "restricted_dry_run_status": getattr(controlled_report, "dry_run_status", "UNKNOWN"), "broker_truth_status": getattr(controlled_report, "broker_truth_status", "UNKNOWN"), "order_preview_status": getattr(controlled_report, "order_preview_status", "UNKNOWN"), "protection_preview_status": getattr(controlled_report, "protection_preview_status", "UNKNOWN"), "real_order_placement_status": getattr(controlled_report, "real_order_placement", "NOT_CALLED")}
                                    self.logs.log("executions", no_exec)
                                    self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "CONTROLLED_LIVE_ENABLEMENT", "primary_reject_reason": "CONTROLLED_LIVE_BLOCKED", "reject_reason": reason})
                                    self.logs.log("alerts", self.alerts.emit("ERROR", "CONTROLLED_LIVE_BLOCK", reason, decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=(controlled_report.to_dict() if hasattr(controlled_report, "to_dict") else {})).__dict__)
                                    return decision
                                approval_marker = controlled_report.approval_remark()
                                if approval_marker not in (executable_plan.remarks or []):
                                    executable_plan.remarks.append(approval_marker)
                                self.logs.log("controlled_live", {**ids, "controlled_live_status": controlled_report.status, "controlled_live_approval_marker": approval_marker, "final_execution_router_decision": "MARKER_ADDED_EXECUTION_ROUTER_MAY_PROCEED", "real_order_placement_status": "NOT_CALLED_BEFORE_EXECUTION_ROUTER"})

                            try:
                                governance_pre = self.governance_engine.pre_order_record(decision, executable_plan, capital_decision)
                                self.logs.log("governance_audit", {**ids, **governance_pre.to_dict()})
                                self.logs.log("decision_snapshots", {**ids, **governance_pre.to_dict()})
                                self.logs.log("order_tags", {**ids, **governance_pre.to_dict()})
                                self.logs.log("compliance_status", {**ids, **governance_pre.to_dict()})
                            except Exception as exc:
                                governance_pre = None
                                self.logs.log("governance_audit", {**ids, "timestamp": datetime.now().isoformat(), "approved": False, "status": "GOVERNANCE_AUDIT_ERROR", "reason": repr(exc), "instrument": decision.instrument, "strategy": decision.selected_strategy})
                            try:
                                smart_exec_decision = self.exec_router.evaluate_smart_execution(executable_plan)
                                self.logs.log("smart_execution", {**ids, **smart_exec_decision.to_dict()})
                            except Exception as exc:
                                smart_exec_decision = None
                                self.logs.log("smart_execution", {**ids, "timestamp": datetime.now().isoformat(), "approved": False, "status": "EVALUATION_ERROR", "reason": repr(exc), "instrument": decision.instrument, "strategy": decision.selected_strategy})
                            try:
                                result = self.exec_router.execute(executable_plan)
                            except SmartExecutionSafetyError as exc:
                                no_exec = {**ids, "status": "NO_EXECUTION", "no_execution_reason": "SMART_EXECUTION_BLOCK", "rejection_stage": "SMART_EXECUTION", "rejection_severity": "HIGH", "reason": str(exc), "reasons": [str(exc)]}
                                self.logs.log("executions", no_exec)
                                self.logs.log("trade_candidates", {**ids, "timestamp": datetime.now().isoformat(), "instrument": decision.instrument, "candidate_strategy": decision.selected_strategy, "eligibility_status": "REJECTED", "rejection_stage": "SMART_EXECUTION", "primary_reject_reason": "SMART_EXECUTION_BLOCK", "reject_reason": str(exc)})
                                self.logs.log("alerts", self.alerts.emit("WARNING", "SMART_EXECUTION_BLOCK", str(exc), decision_id=decision.decision_id, snapshot_id=decision.market_snapshot_id, metadata=(smart_exec_decision.to_dict() if smart_exec_decision else {})).__dict__)
                                return decision
                            self.logs.log("executions", self._with_ids(result if hasattr(result, "__dataclass_fields__") else result, ids))
                            self.logs.log("trades", self._with_ids(result if hasattr(result, "__dataclass_fields__") else result, ids))
                            try:
                                governance_post = self.governance_engine.post_order_record(decision, result, governance_pre)
                                self.logs.log("governance_audit", {**ids, **governance_post.to_dict()})
                                self.logs.log("compliance_exports", {**ids, **governance_post.to_dict()})
                                self.logs.log("order_tags", {**ids, **governance_post.to_dict()})
                                self.logs.log("compliance_status", {**ids, **governance_post.to_dict()})
                            except Exception as exc:
                                self.logs.log("governance_audit", {**ids, "timestamp": datetime.now().isoformat(), "approved": False, "status": "POST_ORDER_GOVERNANCE_AUDIT_ERROR", "reason": repr(exc), "instrument": decision.instrument, "strategy": decision.selected_strategy})
                            if getattr(self.exec_router, "last_quality_report", None):
                                self.logs.log("execution_quality", {**ids, **self.exec_router.last_quality_report.to_dict()})
                            self._emit_trade_execution_alert(decision, result)
                            opened_position = self.position_tracker.record_open_from_trade(result)
                            if opened_position:
                                self.logs.log("position_lifecycle", {**ids, "trade_id": opened_position.trade_id, "status": "POSITION_TRACKING_STARTED", "open_quantity": opened_position.open_quantity, "trade_signature": opened_position.trade_signature, "exposure_signature": opened_position.exposure_signature, "direction": opened_position.direction})
                                try:
                                    self.capital_wallet_resolver.paper_wallet.register_open_trade(capital_decision.required_capital)
                                except Exception as exc:
                                    self.logs.log("capital_events", {**ids, "event_type": "PAPER_WALLET_UPDATE_FAILED", "reason": repr(exc)})
                            persisted_trade_id = self.trade_db.record_trade(decision, result)
                            if persisted_trade_id:
                                self.activity["executed_trades"] += 1
                                self.logs.log("trade_db", {**ids, "trade_id": persisted_trade_id, "status": "SQLITE_TRADE_AUDIT_RECORDED", "db_url": self.settings.get("storage.db.url", "sqlite:///data/optionedge_ai.db")})
        else:
            no_exec_record = {**ids, "status": "NO_EXECUTION", "no_execution_reason": decision.primary_reject_reason or "NO_EXECUTION_PLAN", "rejection_stage": decision.rejection_stage, "reasons": decision.reasons}
            self.logs.log("executions", no_exec_record)
            self._emit_no_execution_alert(decision, no_exec_record)

        self.logs.log("learning", self._learning_record(decision))
        self._update_activity(decision)
        self.logs.log("daily_activity_summary", self._activity_record())
        return decision



    def _is_live_execution_plan(self, plan: Any) -> bool:
        mode = getattr(plan, "mode", "")
        mode_value = mode.value if hasattr(mode, "value") else str(mode)
        return str(mode_value).upper() == "LIVE"

    def _kill_switch_runtime_decision(self) -> Dict[str, Any]:
        try:
            decision = self.kill_switch.assert_trading_allowed()
            return {"approved": bool(decision.approved), "kill_active": bool(decision.kill_active), "reason": decision.reason, "action": decision.action}
        except Exception as exc:
            return {"approved": False, "kill_active": True, "reason": repr(exc), "action": "KILL_SWITCH_STATE_ERROR"}

    def _evaluate_runtime_restricted_live_dry_run(self, *, decision: StrategyDecision, plan: Any, ids: Dict[str, Any], data_truth_safe: bool, capital_truth_safe: bool):
        """Run restricted LIVE dry-run in the runtime path without placing orders."""
        try:
            internal_positions = self.position_tracker.load_open_positions()
        except Exception:
            internal_positions = []
        report = self.restricted_live_dry_run.evaluate(
            plan=plan,
            broker=self.broker,
            internal_positions=internal_positions,
            data_truth_safe=data_truth_safe,
            capital_truth_safe=capital_truth_safe,
            kill_switch_decision=self._kill_switch_runtime_decision(),
        )
        row = {
            **ids,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "instrument": decision.instrument,
            "strategy": getattr(plan, "strategy_name", decision.selected_strategy),
            "controlled_live_status": "RESTRICTED_DRY_RUN_APPROVED" if report.approved else "RESTRICTED_DRY_RUN_BLOCKED",
            "restricted_dry_run_status": report.status,
            "broker_truth_status": report.broker_truth_status,
            "reconciliation_status": report.reconciliation_status,
            "order_preview_status": "READY" if report.order_count else "MISSING",
            "order_count": report.order_count,
            "protection_preview_status": report.protection_plan_status,
            "controlled_live_block_codes": ";".join(report.block_codes),
            "real_order_placement_status": "NOT_CALLED_RESTRICTED_LIVE_DRY_RUN",
        }
        self.logs.log("restricted_live_dry_run", {**row, **report.to_dict()})
        self.logs.log("controlled_live", row)
        for order in report.order_preview:
            self.logs.log("controlled_live_order_preview", {**ids, **order})
        for diff in report.broker_internal_diffs:
            self.logs.log("broker_internal_diff", {**ids, **diff.to_dict()})
        for event in report.state_events:
            self.logs.log("controlled_live_state_events", {**ids, **event.to_dict()})
        return report

    def _manual_approval_record_from_confirmation(self, *, confirmation: Any, plan: Any, capital_decision: Any, restricted_live_report: Any) -> ManualApprovalRecord | None:
        if confirmation is None:
            return None
        confirmation_status = str(getattr(confirmation, "status", "") or "").upper()
        approved = bool(getattr(confirmation, "approved", False)) and not ("BYPASSED" in confirmation_status or "DISABLED" in confirmation_status)
        requested_at = str(getattr(confirmation, "requested_at", "") or "")
        responded_at = str(getattr(confirmation, "responded_at", "") or "")
        timeout_seconds = float(getattr(confirmation, "timeout_seconds", 0.0) or self.settings.get("trade_confirmation.timeout_seconds", 90) or 90)
        expiry_timestamp = ""
        try:
            from datetime import timedelta
            base_text = responded_at or requested_at
            if base_text:
                base_dt = datetime.fromisoformat(base_text.replace("Z", "+00:00"))
                expiry_timestamp = (base_dt + timedelta(seconds=timeout_seconds)).isoformat(timespec="seconds")
        except Exception:
            expiry_timestamp = ""
        order_hash = ""
        try:
            from optionedge_ai.execution.controlled_live_enablement import _order_preview_hash
            order_hash = _order_preview_hash(getattr(restricted_live_report, "order_preview", []) or [])
        except Exception:
            order_hash = ""
        return ManualApprovalRecord(
            decision_id=str(getattr(plan, "decision_id", getattr(confirmation, "decision_id", "")) or ""),
            strategy=str(getattr(plan, "strategy_name", getattr(confirmation, "strategy", "")) or ""),
            symbol=str(getattr(plan, "instrument", getattr(confirmation, "instrument", "")) or ""),
            expiry=str(getattr(plan.legs[0], "expiry", "") if getattr(plan, "legs", None) else ""),
            legs=[{"tradingsymbol": getattr(l, "tradingsymbol", ""), "quantity": getattr(l, "quantity", 0), "transaction": getattr(getattr(l, "transaction", ""), "value", getattr(l, "transaction", ""))} for l in (getattr(plan, "legs", []) or [])],
            max_loss=float(abs(getattr(getattr(plan, "risk_reward", None), "max_loss", 0.0) or 0.0)),
            capital_required=float(abs(getattr(capital_decision, "required_capital", 0.0) or getattr(getattr(plan, "risk_reward", None), "max_loss", 0.0) or 0.0)),
            approved=approved,
            approval_timestamp=responded_at or requested_at,
            expiry_timestamp=expiry_timestamp,
            approver=str(getattr(confirmation, "responder", "") or "TELEGRAM_OR_MANUAL"),
            source=str("TELEGRAM" if getattr(confirmation, "telegram_attempted", False) else "MANUAL_OR_BYPASS"),
            revoked=False,
            order_preview_hash=order_hash,
            risk_hash="",
            metadata=getattr(confirmation, "to_dict", lambda: {})(),
        )

    def _evaluate_runtime_controlled_live_gate(self, *, decision: StrategyDecision, plan: Any, ids: Dict[str, Any], restricted_live_report: Any, confirmation: Any, capital_decision: Any, post_confirmation_data_truth: Any):
        approval = self._manual_approval_record_from_confirmation(
            confirmation=confirmation,
            plan=plan,
            capital_decision=capital_decision,
            restricted_live_report=restricted_live_report,
        )
        try:
            open_positions = self.position_tracker.load_open_positions()
            open_live_trades = sum(1 for row in open_positions if str((row.get("mode") if isinstance(row, dict) else getattr(row, "mode", "")) or "").upper() == "LIVE")
        except Exception:
            open_live_trades = 0
        daily_pnl = float(getattr(getattr(decision, "risk_snapshot", None), "daily_pnl", 0.0) or 0.0)
        report = self.controlled_live_gate.evaluate(
            plan=plan,
            dry_run_report=restricted_live_report,
            manual_approval=approval,
            open_live_trades=open_live_trades,
            daily_pnl=daily_pnl,
            data_truth_safe=bool(getattr(post_confirmation_data_truth, "approved", False)),
            capital_truth_safe=bool(getattr(capital_decision, "approved", False) or str(getattr(getattr(capital_decision, "status", ""), "value", getattr(capital_decision, "status", ""))) == "BYPASSED"),
            kill_switch_decision=self._kill_switch_runtime_decision(),
        )
        row = {
            **ids,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "instrument": decision.instrument,
            "strategy": getattr(plan, "strategy_name", decision.selected_strategy),
            "controlled_live_status": report.status,
            "manual_approval_status": report.manual_approval_status,
            "manual_approval_expiry": report.approval_expiry,
            "restricted_dry_run_status": report.dry_run_status,
            "broker_truth_status": report.broker_truth_status,
            "order_preview_status": report.order_preview_status,
            "protection_preview_status": report.protection_preview_status,
            "controlled_live_block_codes": ";".join(report.block_codes),
            "real_order_placement_status": report.real_order_placement,
            "final_execution_router_decision": "APPROVAL_MARKER_READY" if report.approved else "BLOCKED_BEFORE_EXECUTION_ROUTER",
        }
        self.logs.log("controlled_live", {**row, **report.to_dict()})
        self.logs.log("controlled_live_status", row)
        for event in report.state_events:
            self.logs.log("controlled_live_state_events", {**ids, **event.to_dict()})
        return report

    def _telegram_decision_alerts_enabled(self) -> bool:
        """Return True when decision/no-trade Telegram alerts should be emitted.

        v11.28.11: Telegram credentials can be valid and test messages can work,
        while normal OptionEdge_AI decision results never reach Telegram because
        they are logged as CSV/dashboard rows only. This switch keeps that routing
        explicit and configurable.
        """
        return bool(
            self.settings.get("notifications.telegram.send_decision_alerts",
                self.settings.get("telegram.send_decision_alerts", True)
            )
        )

    def _emit_startup_telegram_diagnostic(self) -> None:
        """Send a one-time startup alert through the real production alert route.

        This is not a direct test-page call. It verifies the same path used by
        live chart/trade/no-trade alerts: AlertManager -> NotificationRouter ->
        TelegramNotifier. If this message reaches Telegram, the runtime route is
        active.
        """
        if not bool(self.settings.get("notifications.telegram.send_startup_alert", self.settings.get("telegram.send_startup_alert", True))):
            return
        try:
            diag = self.notifications.diagnostics()
            msg = (
                "OptionEdge_AI Telegram route is active. "
                f"Config source: {diag.get('telegram_config_source')}. "
                f"Telegram enabled: {diag.get('telegram_enabled')}."
            )
            rec = self.alerts.emit(
                "WARNING",
                "SYSTEM_STARTUP",
                msg,
                metadata={"telegram_diagnostics": diag, "purpose": "startup_route_verification"},
            )
            self.logs.log("alerts", rec.__dict__)
            self.logs.log("notification_diagnostics", {"timestamp": datetime.now().isoformat(), **self.notifications.diagnostics()})
        except Exception as exc:
            self.logs.log("notification_diagnostics", {"timestamp": datetime.now().isoformat(), "status": "STARTUP_TELEGRAM_DIAGNOSTIC_FAILED", "reason": repr(exc)})

    def _emit_trade_execution_alert(self, decision: Any, result: Any) -> None:
        """Emit PAPER/LIVE execution notifications through Telegram route."""
        if not bool(self.settings.get("notifications.telegram.send_trade_execution_alerts", self.settings.get("telegram.send_trade_execution_alerts", True))):
            return
        try:
            data = result.__dict__ if hasattr(result, "__dict__") else (result if isinstance(result, dict) else {})
            status = str(data.get("status") or data.get("execution_status") or "EXECUTED")
            trade_id = str(data.get("trade_id") or getattr(result, "trade_id", "NO_TRADE"))
            strategy = str(getattr(decision, "selected_strategy", "UNKNOWN"))
            instrument = str(getattr(decision, "instrument", "UNKNOWN"))
            msg = f"Trade execution update: {instrument} {strategy} status={status}."
            rec = self.alerts.emit(
                "WARNING",
                "TRADE_EXECUTION",
                msg,
                decision_id=getattr(decision, "decision_id", "NO_DECISION"),
                trade_id=trade_id,
                snapshot_id=getattr(decision, "market_snapshot_id", "NO_SNAPSHOT"),
                metadata={"instrument": instrument, "strategy": strategy, "execution_result": data},
            )
            self.logs.log("alerts", rec.__dict__)
        except Exception as exc:
            self.logs.log("notification_diagnostics", {"timestamp": datetime.now().isoformat(), "status": "TRADE_EXECUTION_ALERT_FAILED", "reason": repr(exc)})

    def _emit_no_execution_alert(self, decision: Any, no_exec_record: Dict[str, Any]) -> None:
        """Emit clear Telegram alerts when the system decides not to trade.

        This is the main v11.28.11 fix. Earlier versions could show the no-trade
        reason in console/dashboard but never send it to Telegram.
        """
        if not self._telegram_decision_alerts_enabled():
            return
        if not bool(self.settings.get("notifications.telegram.send_no_trade_alerts", self.settings.get("telegram.send_no_trade_alerts", True))):
            return
        try:
            instrument = str(getattr(decision, "instrument", "UNKNOWN"))
            strategy = str(getattr(decision, "selected_strategy", "NO_STRATEGY"))
            stage = str(no_exec_record.get("rejection_stage") or getattr(decision, "rejection_stage", "UNKNOWN") or "UNKNOWN")
            reason = str(no_exec_record.get("no_execution_reason") or getattr(decision, "primary_reject_reason", "NO_EXECUTION") or "NO_EXECUTION")
            human = str(getattr(decision, "human_explanation", "") or "")
            score = getattr(decision, "final_score", None)
            di = getattr(decision, "decision_intelligence", {}) or {}
            trade_quality = di.get("trade_intelligence_pre_score") or di.get("trade_quality_score") or no_exec_record.get("trade_quality_score")
            mtf_score = di.get("mtf_gate_score") or no_exec_record.get("mtf_gate_score")
            if human and human != reason:
                msg = f"No trade: {instrument} {strategy}. Reason: {human}"
            else:
                msg = f"No trade: {instrument} {strategy}. Reason: {reason}"
            rec = self.alerts.emit(
                "WARNING",
                "TRADE_DECISION_NO_TRADE",
                msg,
                decision_id=getattr(decision, "decision_id", "NO_DECISION"),
                trade_id="NO_TRADE",
                snapshot_id=getattr(decision, "market_snapshot_id", "NO_SNAPSHOT"),
                metadata={
                    "instrument": instrument,
                    "selected_strategy": strategy,
                    "rejection_stage": stage,
                    "primary_reject_reason": reason,
                    "human_explanation": human,
                    "final_score": score,
                    "trade_quality_score": trade_quality,
                    "mtf_gate_score": mtf_score,
                    "status": getattr(decision, "status", "UNKNOWN"),
                },
            )
            self.logs.log("alerts", rec.__dict__)
            self.logs.log("notification_diagnostics", {"timestamp": datetime.now().isoformat(), "event": "NO_TRADE_ALERT_EMITTED", **self.notifications.diagnostics()})
        except Exception as exc:
            self.logs.log("notification_diagnostics", {"timestamp": datetime.now().isoformat(), "status": "NO_TRADE_ALERT_FAILED", "reason": repr(exc)})


    def _log_mtf_candles_for_dashboard(self, decision, ids: Dict[str, str]) -> None:
        """Persist real broker/Kite MTF candles so Live Chart Cockpit can render OHLC bars.

        The chart page must not depend only on in-memory pipeline candles; it reads
        dashboard logs. This method writes normalized candle rows into the standard
        `data/logs/candles/` category after every scan cycle. No synthetic candle is
        generated here; only actual MTF candles from the snapshot provider are saved.
        """
        mtf = getattr(decision, "mtf_candles", {}) or {}
        if not isinstance(mtf, dict):
            return
        for timeframe, candles in mtf.items():
            if not isinstance(candles, list):
                continue
            for candle in candles[-220:]:
                if not isinstance(candle, dict):
                    continue
                row = {
                    **ids,
                    "instrument": getattr(decision, "instrument", ""),
                    "timeframe": str(timeframe),
                    "timestamp": candle.get("timestamp") or candle.get("time") or candle.get("date"),
                    "open": candle.get("open"),
                    "high": candle.get("high"),
                    "low": candle.get("low"),
                    "close": candle.get("close"),
                    "volume": candle.get("volume", 0),
                    "source": "LIVE_SNAPSHOT_MTF",
                }
                if row["timestamp"] and row["open"] is not None and row["high"] is not None and row["low"] is not None and row["close"] is not None:
                    self.logs.log("candles", row)

    def _enqueue_open_position_management(self, decision) -> None:
        """Run open-position management outside the symbol scan hot path."""
        instrument = getattr(decision, "instrument", "UNKNOWN")
        try:
            cache = getattr(self, "_position_snapshot_cache", {}) or {}
            print(json.dumps({
                "status": "POSITION_SNAPSHOT_CACHE_USED",
                "instrument": instrument,
                "decision_id": getattr(decision, "decision_id", "NO_DECISION"),
                "fresh": bool(cache.get("fresh", False)),
                "updated_at": cache.get("updated_at", ""),
                "timestamp": datetime.now().isoformat(),
            }, default=str), flush=True)
        except Exception:
            pass
        if getattr(self, "_position_refresh_inflight", False):
            return
        self._position_refresh_inflight = True
        def _worker() -> None:
            try:
                print(json.dumps({"status": "POSITION_SNAPSHOT_REFRESH_STARTED", "instrument": instrument, "decision_id": getattr(decision, "decision_id", "NO_DECISION"), "timestamp": datetime.now().isoformat()}, default=str), flush=True)
                self._manage_open_positions(decision)
                try:
                    positions = self.position_tracker.load_open_positions()
                except Exception:
                    positions = []
                self._position_snapshot_cache = {"status": "OK", "positions": positions, "updated_at": datetime.now().isoformat(), "fresh": True}
                print(json.dumps({"status": "POSITION_SNAPSHOT_REFRESH_COMPLETED", "instrument": instrument, "decision_id": getattr(decision, "decision_id", "NO_DECISION"), "open_positions": len(positions or []), "timestamp": datetime.now().isoformat()}, default=str), flush=True)
            except Exception as exc:
                self._position_snapshot_cache = {"status": "FAILED", "positions": [], "updated_at": datetime.now().isoformat(), "fresh": False, "reason": repr(exc)}
                try:
                    print(json.dumps({"status": "POSITION_SNAPSHOT_REFRESH_FAILED", "instrument": instrument, "decision_id": getattr(decision, "decision_id", "NO_DECISION"), "reason": repr(exc), "timestamp": datetime.now().isoformat()}, default=str), flush=True)
                except Exception:
                    pass
            finally:
                self._position_refresh_inflight = False
        try:
            self._post_decision_executor.submit(_worker)
        except Exception as exc:
            self._position_refresh_inflight = False
            try:
                print(json.dumps({"status": "POSITION_SNAPSHOT_REFRESH_FAILED", "instrument": instrument, "reason": repr(exc), "timestamp": datetime.now().isoformat()}, default=str), flush=True)
            except Exception:
                pass

    def _manage_open_positions(self, decision) -> None:
        """Evaluate partial exits and broker reconciliation for existing positions."""
        try:
            positions = self.position_tracker.load_open_positions()
        except Exception as exc:
            self.logs.log("position_lifecycle", {"schema_version": SCHEMA_VERSION, "status": "LOAD_FAILED", "reason": repr(exc)})
            return
        if not positions:
            checklist = self.live_readiness_checklist.evaluate()
            self.logs.log("live_readiness_checklist", checklist.__dict__)
            return
        repair_result = self.startup_position_repair.repair()
        self.logs.log("position_reconciliation_repair", repair_result.to_dict())
        if repair_result.repaired_count:
            positions = self.position_tracker.load_open_positions()
            if not positions:
                self.logs.log("live_readiness_checklist", self.live_readiness_checklist.evaluate().__dict__)
                return
        if not repair_result.approved:
            self.logs.log("alerts", self.alerts.emit("FATAL", "POSITION_RECONCILIATION_REPAIR_REQUIRED", repair_result.reason, decision_id=getattr(decision, "decision_id", "NO_DECISION"), metadata=repair_result.to_dict()).__dict__)
            self.kill_switch.pause_trading("POSITION_RECONCILIATION_REPAIR_REQUIRED", source="RECONCILIATION_REPAIR")
            return
        mtm_context_by_trade = self._refresh_open_position_mtm(positions)
        context = {
            "decision_id": getattr(decision, "decision_id", "NO_DECISION"),
            "chart_direction": getattr(getattr(decision, "chart_snapshot", None), "final_direction", "UNKNOWN"),
            "chart_target_hit": False,
            "chart_invalidation_hit": False,
            "smc_conflict": bool((getattr(getattr(decision, "chart_snapshot", None), "metadata", {}) or {}).get("smc_hard_reject_flag", False)),
            "mtf_alignment_break": False,
            "vwap_loss": False,
        }
        recon = self.live_reconciliation_manager.reconcile_positions(positions)
        self.logs.log("broker_reconciliation", recon.__dict__)
        hard_recon = self.reconciliation_hard_gate.evaluate(positions)
        self.logs.log("broker_reconciliation_hard_gate", hard_recon.to_dict())
        if recon.status == "DESYNC" or not hard_recon.approved:
            mismatches = list(getattr(recon, "mismatches", []) or []) + list(hard_recon.mismatches or [])
            self.logs.log("alerts", self.alerts.emit("FATAL", "BROKER_DESYNC", "; ".join(mismatches), decision_id=getattr(decision, "decision_id", "NO_DECISION"), metadata=hard_recon.to_dict()).__dict__)
            self.kill_switch.pause_trading("BROKER_DESYNC_ALERT", source="RECONCILIATION")
        for p in positions:
            position_context = {**context, **mtm_context_by_trade.get(p.trade_id, {})}
            partial = self.partial_exit_engine.evaluate(p, position_context)
            self.logs.log("partial_exit", partial.__dict__)
            for action in partial.actions:
                result = self.exit_order_router.route(p, action)
                self.logs.log("exit_orders", result.__dict__)
                # Stage completion and booked lifecycle updates are allowed only
                # after simulated PAPER fill, dry-run audit, or broker-confirmed
                # LIVE close.  LIVE_EXIT_SENT is intentionally not enough.
                if result.status in {"PAPER_EXIT_FILLED", "LIVE_EXIT_FILLED_CONFIRMED", "LIVE_EXIT_DRY_RUN"}:
                    self.position_tracker.mark_stage_complete(p.trade_id, action.stage_name)
                    if result.status == "PAPER_EXIT_FILLED":
                        current_spread = float(position_context.get("current_spread_value") or p.metadata.get("current_spread_value") or p.entry_price or 0.0)
                        self.position_tracker.apply_exit_fill(p.trade_id, action.exit_quantity, current_spread, action.reason)
                    elif result.status == "LIVE_EXIT_FILLED_CONFIRMED":
                        # Do not book a live P&L unless the router confirmed every
                        # leg-close order.  Use the latest spread value as the
                        # conservative strategy-unit exit price until broker
                        # average prices are reconciled by the broker sync layer.
                        current_spread = float(position_context.get("current_spread_value") or p.metadata.get("current_spread_value") or p.entry_price or 0.0)
                        self.position_tracker.apply_exit_fill(p.trade_id, action.exit_quantity, current_spread, action.reason)
            if partial.actions:
                self.logs.log("alerts", self.alerts.emit("INFO", "PARTIAL_EXIT", f"{p.instrument} {p.trade_id}: {len(partial.actions)} exit action(s)", decision_id=p.decision_id, trade_id=p.trade_id, snapshot_id=p.snapshot_id).__dict__)
        checklist = self.live_readiness_checklist.evaluate({"partial_exit_tested": True, "trailing_stop_tested": True, "dashboard_live": True, "telegram_alerts_working": True})
        self.logs.log("live_readiness_checklist", checklist.__dict__)

    def _refresh_open_position_mtm(self, positions) -> Dict[str, Dict[str, Any]]:
        """Refresh latest option-leg prices and persist MTM for PAPER/LIVE dashboard.

        Without this, dashboard open positions show entry values only and current
        price/P&L remain zero. This method only reads market data; it never sends
        orders. LIVE safety is unaffected.
        """
        symbols = []
        for p in positions:
            for leg in getattr(p, "legs", []) or []:
                sym = getattr(leg, "tradingsymbol", None)
                if sym:
                    symbols.append(sym)
        prices: Dict[str, float] = {}
        try:
            if hasattr(self.broker, "ltp"):
                prices = self.broker.ltp(symbols) or {}
        except Exception as exc:
            self.logs.log("position_lifecycle", {"schema_version": SCHEMA_VERSION, "status": "MTM_PRICE_LOOKUP_FAILED", "reason": repr(exc)})
            prices = {}
        context_by_trade: Dict[str, Dict[str, Any]] = {}
        updated = False
        for p in positions:
            try:
                before = getattr(p, "net_pnl", 0.0)
                p.update_pnl(prices)
                snap = build_position_price_snapshot(
                    getattr(p, "legs", []) or [],
                    strategy=getattr(p, "strategy", ""),
                    broker_prices=prices,
                    realized_pnl=getattr(p, "realized_pnl", 0.0),
                    source="broker_ltp" if prices else "last_known_leg_price",
                )
                current_price = snap.current_spread_value
                p.metadata = dict(getattr(p, "metadata", {}) or {})
                p.metadata.update(snap.to_dict())
                p.metadata.update({"current_price": current_price, "mtm_updated_at": datetime.now().isoformat()})
                context_by_trade[p.trade_id] = {"current_price": current_price, "entry_spread_value": snap.entry_spread_value, "current_spread_value": snap.current_spread_value, "spread_qty": snap.spread_qty, "price_status": snap.price_status, "pnl_reliability": snap.pnl_reliability, "unrealized_pnl": p.unrealized_pnl, "net_pnl": p.net_pnl}
                updated = updated or before != getattr(p, "net_pnl", 0.0) or bool(prices)
                self.logs.log("position_lifecycle", {
                    "schema_version": SCHEMA_VERSION,
                    "timestamp": datetime.now().isoformat(),
                    "decision_id": getattr(p, "decision_id", "NO_DECISION"),
                    "trade_id": getattr(p, "trade_id", "NO_TRADE"),
                    "snapshot_id": getattr(p, "snapshot_id", "NO_SNAPSHOT"),
                    "instrument": getattr(p, "instrument", ""),
                    "status": "POSITION_MTM_UPDATED",
                    "current_price": current_price,
                    "entry_spread_value": snap.entry_spread_value,
                    "current_spread_value": snap.current_spread_value,
                    "spread_qty": snap.spread_qty,
                    "leg_qty_total": snap.leg_qty_total,
                    "price_status": snap.price_status,
                    "pnl_reliability": snap.pnl_reliability,
                    "mtm_warning": snap.warning,
                    "unrealized_pnl": getattr(p, "unrealized_pnl", 0.0),
                    "realized_pnl": getattr(p, "realized_pnl", 0.0),
                    "net_pnl": getattr(p, "net_pnl", 0.0),
                    "open_quantity": getattr(p, "open_quantity", 0),
                    "price_source": snap.mtm_source,
                })
            except Exception as exc:
                self.logs.log("position_lifecycle", {"schema_version": SCHEMA_VERSION, "status": "MTM_UPDATE_FAILED", "trade_id": getattr(p, "trade_id", "NO_TRADE"), "reason": repr(exc)})
        try:
            if updated:
                self.position_tracker.save_open_positions(positions)
        except Exception as exc:
            self.logs.log("position_lifecycle", {"schema_version": SCHEMA_VERSION, "status": "MTM_SAVE_FAILED", "reason": repr(exc)})
        return context_by_trade

    def _publish_unified_truth(self, decision, *, stage: str, data_truth=None, capital_decision=None, broker_reconciliation=None, alert_record=None, execution_record=None):
        """Publish one normalized truth_id across decision/dashboard/report/audit surfaces.

        This is intentionally non-throwing. Trading safety is still enforced by
        the dedicated data-truth/capital/broker/governance gates; this publisher
        makes their inputs and outputs visible through one auditable stream.
        """
        try:
            return self.unified_truth_hub.publish_decision_truth(
                logs=self.logs,
                decision=decision,
                stage=stage,
                data_truth=data_truth,
                capital_decision=capital_decision,
                broker_reconciliation=broker_reconciliation,
                alert_record=alert_record,
                execution_record=execution_record,
                mode=str(self.settings.get("trading.mode", self.settings.get("mode", "PAPER_OR_LIVE_CONTEXT"))),
            )
        except Exception as exc:
            try:
                self.logs.log("unified_data_truth", {
                    "timestamp": datetime.now().isoformat(),
                    "stage": stage,
                    "instrument": getattr(decision, "instrument", "UNKNOWN"),
                    "decision_id": getattr(decision, "decision_id", "NO_DECISION"),
                    "global_status": "PUBLISH_ERROR",
                    "gate_approved": False,
                    "gate_action": "WAIT",
                    "gate_reason": repr(exc),
                })
            except Exception:
                pass
            return None

    def _ids(self, decision) -> Dict[str, str]:
        return {"schema_version": getattr(decision, "schema_version", SCHEMA_VERSION), "decision_id": getattr(decision, "decision_id", "NO_DECISION"), "trade_id": "NO_TRADE", "snapshot_id": getattr(decision, "market_snapshot_id", "NO_SNAPSHOT"), "market_snapshot_id": getattr(decision, "market_snapshot_id", ""), "option_chain_snapshot_id": getattr(decision, "option_chain_snapshot_id", "")}

    def _with_ids(self, obj: Any, ids: Dict[str, str]) -> Dict[str, Any]:
        record = to_flat_dict(obj) if hasattr(obj, "__dataclass_fields__") else dict(obj or {})
        for k, v in ids.items():
            record.setdefault(k, v)
        return record

    def _decision_summary_record(self, d) -> Dict[str, Any]:
        rr = d.risk_reward
        chart = d.chart_snapshot
        pc = getattr(d, "professional_context", None)
        missing = []
        if pc:
            missing = (getattr(pc, "metadata", {}) or {}).get("missing_context", []) or []
        return {
            "schema_version": d.schema_version,
            "decision_id": d.decision_id,
            "trade_id": "NO_TRADE",
            "snapshot_id": d.market_snapshot_id,
            "market_snapshot_id": d.market_snapshot_id,
            "option_chain_snapshot_id": d.option_chain_snapshot_id,
            "timestamp": d.timestamp.isoformat(),
            "instrument": d.instrument,
            "status": d.status.value,
            "final_action": d.final_action or ("EXECUTE" if d.execution_plan else "NO_TRADE"),
            "selected_strategy": d.selected_strategy,
            "selected_strategy_display": display_strategy(getattr(d, "selected_strategy", None)),
            "selected_strategy_source": getattr(d, "selected_strategy_source", "UNKNOWN"),
            "strategy_approval_status": getattr(d, "strategy_approval_status", "UNKNOWN"),
            "approved_executable_strategy": getattr(d, "approved_executable_strategy", ""),
            "best_rejected_strategy": getattr(d, "best_rejected_strategy", ""),
            "final_trade_status": getattr(d, "final_trade_status", d.status.value),
            "final_score": d.final_score,
            "market_setup_score": (getattr(d, "decision_intelligence", {}) or {}).get("market_setup_score"),
            "best_candidate_score": (getattr(d, "decision_intelligence", {}) or {}).get("best_candidate_score"),
            "approved_executable_strategy_score": (getattr(d, "decision_intelligence", {}) or {}).get("approved_executable_strategy_score"),
            "final_trade_score": (getattr(d, "decision_intelligence", {}) or {}).get("final_trade_score"),
            "regime": d.regime.primary_regime.value,
            "time_segment": d.regime.time_segment,
            "chart_direction": chart.final_direction,
            "chart_score": chart.chart_score,
            "rr_ratio": rr.rr_ratio if rr else None,
            "probability_of_profit": rr.probability_of_profit if rr else None,
            "net_expected_value": rr.net_expected_value if rr else None,
            "risk_reward_approved": rr.approved if rr else None,
            "primary_reject_reason": d.primary_reject_reason,
            "secondary_reject_reasons": d.secondary_reject_reasons,
            "rejection_stage": d.rejection_stage,
            "rejection_severity": d.rejection_severity,
            "human_explanation": d.human_explanation,
            "trade_quality_score": (getattr(d, "decision_intelligence", {}) or {}).get("trade_quality_score"),
            "intelligence_action": (getattr(d, "decision_intelligence", {}) or {}).get("action"),
            "intelligence_recommended_action": (getattr(d, "decision_intelligence", {}) or {}).get("recommended_action"),
            "intelligence_position_size_hint": (getattr(d, "decision_intelligence", {}) or {}).get("position_size_hint"),
            "intelligence_primary_reason": ((getattr(d, "decision_intelligence", {}) or {}).get("hard_reject_reasons") or [""])[0] if isinstance((getattr(d, "decision_intelligence", {}) or {}).get("hard_reject_reasons"), list) else "",
            "intelligence_summary": (getattr(d, "decision_intelligence", {}) or {}).get("dashboard_summary", {}),
            "professional_context_missing": missing,
            "data_source": d.data_source,
            "reasons": d.reasons,
            **risk_display_fields(getattr(d, "risk_snapshot", None)),
            "capital_used_display": "N/A" if str(getattr(getattr(d, "risk_snapshot", None), "status", "") or "").upper() == "NOT_EVALUATED" else getattr(getattr(d, "risk_snapshot", None), "capital_used", None),
            "capital_truth_status": "NOT_EVALUATED" if str(getattr(getattr(d, "risk_snapshot", None), "status", "") or "").upper() == "NOT_EVALUATED" else "EVALUATED",
        }

    def _candidate_records(self, d):
        rr = d.risk_reward
        for c in d.candidates:
            yield {
                "schema_version": d.schema_version,
                "decision_id": d.decision_id,
                "trade_id": "NO_TRADE",
                "snapshot_id": d.market_snapshot_id,
                "timestamp": d.timestamp.isoformat(),
                "instrument": d.instrument,
                "candidate_strategy": c.profile.name,
                "family": c.profile.family.value,
                "rank": c.rank,
                "score": c.score,
                "raw_score": c.raw_score,
                "adjusted_score": c.adjusted_score,
                "normalized_score": c.normalized_score,
                "final_trade_score": c.final_trade_score,
                "eligibility_status": c.eligibility_status,
                "rejection_stage": c.rejection_stage,
                "primary_reject_reason": c.primary_reject_reason,
                "secondary_reject_reasons": c.secondary_reject_reasons,
                "reject_reason": c.human_explanation,
                "regime": d.regime.primary_regime.value,
                "chart_direction": d.chart_snapshot.final_direction,
                "rr_ratio": rr.rr_ratio if rr else None,
                "pop": rr.probability_of_profit if rr else None,
                "net_ev": rr.net_expected_value if rr else None,
                "trade_quality_score": c.score_breakdown.get("trade_quality_score"),
                "trade_intelligence_pre_score": c.score_breakdown.get("trade_intelligence_pre_score"),
                "mtf_gate_score": c.score_breakdown.get("mtf_gate_score"),
                "adaptive_required_score": c.score_breakdown.get("adaptive_required_score"),
                "adaptive_required_execute_score": c.score_breakdown.get("adaptive_required_execute_score"),
                "trend_day_type": c.score_breakdown.get("trend_day_type"),
                "lunch_context": c.score_breakdown.get("lunch_context"),
                "continuation_permission": c.score_breakdown.get("continuation_permission"),
                "trade_intelligence_action": c.score_breakdown.get("trade_intelligence_action"),
                "ai_shadow_confidence": c.score_breakdown.get("ai_shadow_confidence"),
                "ai_shadow_entry_quality": c.score_breakdown.get("ai_shadow_entry_quality"),
                "ai_shadow_breakout_probability": c.score_breakdown.get("ai_shadow_breakout_probability"),
                "ai_shadow_slippage_risk": c.score_breakdown.get("ai_shadow_slippage_risk"),
                "ai_shadow_false_breakout_probability": c.score_breakdown.get("ai_shadow_false_breakout_probability"),
                "ai_shadow_action": c.score_breakdown.get("ai_shadow_action"),
                "ai_shadow_authority": c.score_breakdown.get("ai_shadow_authority"),
            }

    def _learning_record(self, d) -> Dict[str, Any]:
        rr = d.risk_reward
        row_type = "TRADE_OPENED" if d.execution_plan else "DECISION_REJECTED" if d.status.value == "REJECTED" else "NO_TRADE"
        return {
            "schema_version": d.schema_version,
            "decision_id": d.decision_id,
            "trade_id": "NO_TRADE",
            "snapshot_id": d.market_snapshot_id,
            "timestamp": d.timestamp.isoformat(),
            "row_type": row_type,
            "instrument": d.instrument,
            "selected_strategy": d.selected_strategy,
            "status": d.status.value,
            "final_score": d.final_score,
            "regime": d.regime.primary_regime.value,
            "time_segment": d.regime.time_segment,
            "regime_confidence": d.regime.confidence,
            "chart_direction": d.chart_snapshot.final_direction,
            "chart_score": d.chart_snapshot.chart_score,
            "chart_confidence": d.chart_snapshot.confidence,
            "chart_approved": d.chart_snapshot.approved,
            "chart_invalidation_level": d.chart_snapshot.invalidation_level,
            "chart_target_level": d.chart_snapshot.target_level,
            "data_source": d.data_source,
            "rr_ratio": rr.rr_ratio if rr else None,
            "net_ev": rr.net_expected_value if rr else None,
            "primary_reject_reason": d.primary_reject_reason,
            "secondary_reject_reasons": d.secondary_reject_reasons,
            "rejection_stage": d.rejection_stage,
            "outcome_pending": bool(d.execution_plan),
            "reasons": d.reasons,
        }

    def _professional_context_summary(self, d) -> Dict[str, Any]:
        pc = d.professional_context
        meta = getattr(pc, "metadata", {}) or {}
        return {**self._ids(d), "timestamp": pc.timestamp.isoformat(), "instrument": d.instrument, "composite_score": pc.composite_score, "permission": pc.permission, "global_bias": pc.global_context.global_bias, "global_risk_score": pc.global_context.global_risk_score, "institutional_bias": pc.institutional_activity.bias, "institutional_score": pc.institutional_activity.score, "order_flow_bias": pc.order_flow.bias, "order_flow_score": pc.order_flow.score, "market_profile_state": pc.market_profile.profile_state, "buyer_score": pc.buyer_seller.buyer_score, "seller_score": pc.buyer_seller.seller_score, "favored_side": pc.buyer_seller.favored_side, "missing_context": meta.get("missing_context", []), "context_confidence": meta.get("context_confidence"), "reasons": pc.reasons}

    def _log_premarket_once(self, d, ids):
        if not bool(self.settings.get("pre_market.save_report", True)):
            return
        once = bool(self.settings.get("pre_market.once_per_session", True))
        key = f"{datetime.now().date()}:{d.instrument}"
        if once and key in self._premarket_logged_keys:
            return
        self._premarket_logged_keys.add(key)
        report = d.professional_context.pre_market_report
        self.logs.log("pre_market_report", {**ids, "timestamp": report.timestamp.isoformat(), "instrument": d.instrument, "summary": report.summary, "bias": report.bias, "preferred_strategy_families": report.preferred_strategy_families, "blocked_strategy_families": report.blocked_strategy_families, "risk_multiplier": report.risk_multiplier, "checklist": report.checklist})

    def _log_jsonl(self, category: str, obj: Any, ids: Dict[str, str] | None = None) -> Path:
        day = datetime.now().strftime("%Y-%m-%d")
        folder = self.base_log_path / category
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{category}_{day}.jsonl"
        record = to_flat_dict(obj) if hasattr(obj, "__dataclass_fields__") else dict(obj or {})
        if ids:
            for k, v in ids.items():
                record.setdefault(k, v)
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, default=str, ensure_ascii=False) + "\n")
        return path

    def _update_activity(self, d) -> None:
        self.activity["total_scans"] += 1
        if d.instrument == "NIFTY":
            self.activity["nifty_scans"] += 1
        if d.instrument == "BANKNIFTY":
            self.activity["banknifty_scans"] += 1
        if d.execution_plan:
            self.activity["approved_trades"] += 1
        elif d.status.value == "REJECTED":
            self.activity["rejected_trades"] += 1
            r = d.primary_reject_reason or "UNCLASSIFIED"
            self.activity["rejection_counts"][r] = self.activity["rejection_counts"].get(r, 0) + 1
        else:
            self.activity["no_trade"] += 1

    def _activity_record(self) -> Dict[str, Any]:
        rc = self.activity["rejection_counts"]
        top = max(rc.items(), key=lambda kv: kv[1])[0] if rc else "NONE"
        return {"schema_version": SCHEMA_VERSION, "decision_id": "SESSION", "trade_id": "NO_TRADE", "snapshot_id": datetime.now().date().isoformat(), "timestamp": datetime.now().isoformat(), **self.activity, "top_rejection_reason": top}

    def _apply_manual_command_if_any(self):
        command = self.manual.read_pending()
        if not command:
            return None
        result = ManualControlResult(command.command_id, command.command, "IGNORED", command.reason, command.payload)
        if command.command == "PAUSE_TRADING":
            d = self.kill_switch.pause_trading(command.reason, source="MANUAL")
            result = ManualControlResult(command.command_id, command.command, d.action, d.reason, d.metadata)
        elif command.command == "RESUME_TRADING":
            d = self.kill_switch.resume_trading(command.reason, source="MANUAL")
            result = ManualControlResult(command.command_id, command.command, d.action, d.reason, d.metadata)
        elif command.command == "KILL_SWITCH":
            d = self.kill_switch.trip(command.reason, source="MANUAL", metadata=command.payload)
            result = ManualControlResult(command.command_id, command.command, d.action, d.reason, d.metadata)
        elif command.command == "CLEAR_KILL_SWITCH":
            d = self.kill_switch.clear(command.reason, source="MANUAL", metadata=command.payload)
            result = ManualControlResult(command.command_id, command.command, d.action, d.reason, d.metadata)
        elif command.command == "FORCE_SQUARE_OFF":
            sq = self.squareoff.squareoff_all(command.reason)
            result = ManualControlResult(command.command_id, command.command, sq.status, command.reason, {"squareoff": sq.__dict__})
        elif command.command == "CANCEL_ALL_ORDERS":
            cancels = self.order_supervisor.cancel_open_orders()
            result = ManualControlResult(command.command_id, command.command, "CANCEL_REQUESTED", command.reason, {"results": cancels})
        self.manual.acknowledge(command, result)
        return result
