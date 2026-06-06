from __future__ import annotations
import time
from datetime import datetime
from uuid import uuid4
from typing import Any

from optionedge_ai.contracts.enums import DecisionStatus, OrderType, TradingMode, MarketRegime
from optionedge_ai.contracts.models import StrategyDecision, ExecutionPlan, PortfolioRiskSnapshot, RegimeSnapshot, ChartIntelligenceSnapshot, OptionChainSnapshot, NewsEventSnapshot, GreeksSurfaceSnapshot, MarketSnapshot
from optionedge_ai.strategies.strategy_registry import StrategyRegistry
from optionedge_ai.strategies.strategy_factory_engine import StrategyFactoryEngine
from optionedge_ai.option_chain.option_chain_analyzer import OptionChainAnalyzer
from optionedge_ai.volatility.volatility_engine import VolatilityEngine
from optionedge_ai.volatility import VolatilityIntelligenceEngine
from optionedge_ai.volatility.models import VolatilityIntelligenceSnapshot
from optionedge_ai.contracts.models import VolatilitySnapshot
from optionedge_ai.news_events.manual_event_loader import ManualEventLoader
from optionedge_ai.regime.regime_classifier import RegimeClassifier
from optionedge_ai.strategy_selection.strategy_scorecard import StrategyScorecard
from optionedge_ai.strategy_selection.risk_adjusted_selector import RiskAdjustedSelector
from optionedge_ai.strike_selection.final_strike_engine import FinalStrikeEngine
from optionedge_ai.risk_reward.rr_calculator import RiskRewardCalculator
from optionedge_ai.risk.pre_trade_risk import PreTradeRiskChecker
from optionedge_ai.entry_exit.entry_exit_engine import EntryExitEngine
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider, LiveSnapshotBundle, DataQualityReport
from optionedge_ai.data.data_quality_checker import DataQualityChecker
from optionedge_ai.portfolio.portfolio_risk_monitor import PortfolioRiskMonitor
from optionedge_ai.greeks.institutional_greeks_engine import InstitutionalGreeksEngine
from optionedge_ai.chart_intelligence.chart_intelligence_engine import ChartIntelligenceEngine
from optionedge_ai.professional_context.professional_context_engine import ProfessionalContextEngine, ProfessionalContextSnapshot
from optionedge_ai.global_context.global_risk_score import GlobalContextSnapshot
from optionedge_ai.institutional_activity.institutional_bias_score import InstitutionalActivitySnapshot
from optionedge_ai.order_flow.order_flow_score import OrderFlowSnapshot
from optionedge_ai.market_profile.market_profile_engine import MarketProfileSnapshot
from optionedge_ai.buyer_seller_intelligence.buyer_seller_decision_engine import BuyerSellerSnapshot
from optionedge_ai.pre_market.market_bias_builder import MarketBiasSnapshot
from optionedge_ai.pre_market.daily_trade_plan_builder import DailyTradePlan
from optionedge_ai.pre_market.pre_market_report_generator import PreMarketReport
from optionedge_ai.decisioning.rejection_classifier import RejectionClassifier
from optionedge_ai.market_prediction import MarketMovePredictionEngine, MarketPredictionInput
from optionedge_ai.market_prediction.schemas import MarketPredictionReport, SCHEMA_VERSION
from optionedge_ai.intelligence import TradeDecisionIntelligenceLayer
from optionedge_ai.intelligence.market_playbook_matrix import MarketPlaybookClassifier, StrategyPlaybookMatrix, PlaybookStrategySelector
from optionedge_ai.intelligence.tradable_opportunity_engine import TradableOpportunityEngine
from optionedge_ai.intelligence.trend_maturity_late_entry_detector import TrendMaturityAndLateEntryDetector
from optionedge_ai.small_capital import SmallCapitalCandidateOptimizer
from optionedge_ai.ai_research import AIShadowDecisionEngine
from optionedge_ai.execution.spread_leg_validator import SpreadLegValidator
from optionedge_ai.quant.pop_ev_audit import PopEvReliabilityAuditor
from optionedge_ai.decisioning.trade_setup_watch import TradeSetupWatchEngine
from optionedge_ai.decisioning.decision_truth_guard import DecisionTruthGuard
from optionedge_ai.decision_truth import DecisionTruthLogger, DecisionTruthProofBuilder
from optionedge_ai.decision_truth.latency_profiler import DecisionLatencyProfiler, HotPathFunctionProfiler
from optionedge_ai.pricing import ExecutableSpreadPricingEngine
from optionedge_ai.strategy_construction import ExpirySelectionEngine, StrikeCombinationOptimizer
from optionedge_ai.orchestration.decision_scan_truth import attach_truth
from optionedge_ai.data.mtf_availability_truth import build_mtf_availability_truth
from optionedge_ai.data.expiry_universe_truth import build_expiry_universe_truth
from optionedge_ai.context.context_freshness_truth import infer_freshness, source_version_from_path
from optionedge_ai.decisioning.decision_basis_truth import build_decision_basis_truth
from optionedge_ai.decisioning.operator_display_normalizer import display_strategy, risk_display_fields
from optionedge_ai.market.market_time_taxonomy import normalize_market_time_segment
from optionedge_ai.runtime import ApiRepairPriority, ApiRepairRequest, ApiRepairScheduler, DecisionRequestCoalescer, DecisionRequestToken, WarmStatePreparationWorker
from optionedge_ai.state_store import (
    BrokerTruthStore,
    DedicatedStateStoreSnapshotProvider,
    DecisionSnapshotEnvelope,
    IdempotencyStateStore,
    LiveDataAdapterContract,
    MarketDataSourceType,
    PositionStateStore,
    QuoteStateStore,
    OptionChainStateStore,
    CandleStateBuilder,
    MTFStateStore,
    FeatureStateStore,
    RiskStateStore,
    SnapshotReadService,
    HotPathPurityGuard,
    VersionedDecisionStateStore,
    live_data_adapter_contract_from_option_rows,
)



class DecisionPipeline:
    """Single-cycle decision pipeline with v11.2 eligibility/rejection controls."""

    def __init__(self, settings, broker=None):
        self.settings = settings
        self.broker = broker
        self.registry = StrategyRegistry()
        self.strategy_factory = StrategyFactoryEngine(settings)
        self.snapshot_provider = LiveSnapshotProvider(settings, broker)
        self.data_quality = DataQualityChecker()
        self.chain_analyzer = OptionChainAnalyzer()
        self.vol_engine = VolatilityEngine()
        self.volatility_intelligence = VolatilityIntelligenceEngine(settings)
        self.event_loader = ManualEventLoader(settings.get("news_events.manual_calendar_path", "config/manual_events.csv"), settings.get("news_events.high_impact_event_lock_minutes_before", 30), settings.get("news_events.high_impact_event_lock_minutes_after", 20))
        self.regime_classifier = RegimeClassifier()
        self.scorecard = StrategyScorecard(settings)
        self.selector = RiskAdjustedSelector()
        self.strikes = FinalStrikeEngine(settings.get("greeks.risk_free_rate", 0.065), settings.get("greeks.fallback_iv", 0.18))
        self.rr_calc = RiskRewardCalculator(slippage_pct=settings.get("risk_reward.slippage_pct", 0.15), settings=settings)
        self.entry_exit = EntryExitEngine()
        self.portfolio = PortfolioRiskMonitor(broker, settings)
        self.institutional_greeks = InstitutionalGreeksEngine(settings.get("greeks.risk_free_rate", 0.065), settings.get("greeks.fallback_iv", 0.18), settings.get("greeks.holidays", []))
        self.chart_engine = ChartIntelligenceEngine(settings.get("chart_intelligence", {}))
        self.professional_context = ProfessionalContextEngine(settings)
        self.rejector = RejectionClassifier()
        self.market_prediction_engine = MarketMovePredictionEngine(settings.get("market_prediction", {}))
        self.trade_intelligence = TradeDecisionIntelligenceLayer(settings)
        self.small_capital_optimizer = SmallCapitalCandidateOptimizer({
            "enabled": settings.get("small_capital_intelligence.enabled", True),
            "small_capital_threshold": settings.get("small_capital_intelligence.small_capital_threshold", 75000.0),
            "micro_capital_threshold": settings.get("small_capital_intelligence.micro_capital_threshold", 30000.0),
        })
        self.ai_shadow_engine = AIShadowDecisionEngine(settings)
        self.spread_leg_validator = SpreadLegValidator()
        self.pop_ev_auditor = PopEvReliabilityAuditor()
        self.trade_setup_watch = TradeSetupWatchEngine()
        self.decision_truth_guard = DecisionTruthGuard(settings)
        self.decision_truth_builder = DecisionTruthProofBuilder()
        self.decision_truth_logger = DecisionTruthLogger(
            settings.get("decision_truth.logging.path", "data/logs/decision_truth"),
            enabled=settings.get("decision_truth.logging.enabled", True),
            queue_maxsize=settings.get("decision_truth.logging.queue_maxsize", 50000),
        )
        self.executable_pricing = ExecutableSpreadPricingEngine(settings)
        self.expiry_selection = ExpirySelectionEngine(settings)
        self.strike_optimizer = StrikeCombinationOptimizer(settings, self.executable_pricing)
        self.trend_maturity_detector = TrendMaturityAndLateEntryDetector(settings)
        self.tradable_opportunity_engine = TradableOpportunityEngine(settings)
        self.market_playbook_classifier = MarketPlaybookClassifier()
        self.strategy_playbook_matrix = self.market_playbook_classifier.matrix
        self.playbook_strategy_selector = PlaybookStrategySelector(self.strategy_playbook_matrix)
        self.require_symbol_resolution = bool(settings.get("execution.require_symbol_resolution_before_execution", True))
        self.stage_event_sink = None  # v11_28_130: orchestrator hook for live active-stage diagnostics
        self._chart_context_cache: dict[str, tuple[str, Any]] = {}
        self._preflight_snapshot_cache: dict[str, tuple[str, Any]] = {}
        self.versioned_state_store = VersionedDecisionStateStore(
            default_ttl_ms=float(settings.get("versioned_state.default_ttl_ms", settings.get("versioned_state.retention_ttl_ms", 15000.0)) or 15000.0),
            max_records=int(settings.get("versioned_state.max_records", 32) or 32),
        )
        self.quote_state_store = QuoteStateStore(
            freshness_limit_ms=float(settings.get("quote_state.freshness_limit_ms", settings.get("data_quality.max_quote_age_ms", 7000.0)) or 7000.0),
        )
        self.option_chain_state_store = OptionChainStateStore(
            freshness_limit_ms=float(settings.get("option_chain_state.freshness_limit_ms", settings.get("data_quality.max_quote_age_ms", 7000.0)) or 7000.0),
        )
        if hasattr(self.option_chain_state_store, "bind_to_quote_store"):
            self.option_chain_state_store.bind_to_quote_store(self.quote_state_store)
        self.candle_state_builder = CandleStateBuilder(
            max_1m_candles=int(settings.get("candle_state.max_1m_candles", 600) or 600),
            builder_lag_limit_ms=float(settings.get("candle_state.builder_lag_limit_ms", 90000.0) or 90000.0),
        )
        self.mtf_state_store = MTFStateStore(
            required_timeframes=tuple(settings.get("mtf_state.required_timeframes", ["1m", "3m", "5m", "15m", "30m"]) or ["1m", "3m", "5m", "15m", "30m"]),
            freshness_limit_ms=float(settings.get("mtf_state.freshness_limit_ms", 90000.0) or 90000.0),
        )
        self.feature_state_store = FeatureStateStore()
        if hasattr(self.quote_state_store, "subscribe"):
            self.quote_state_store.subscribe(self._on_quote_state_update_for_phase4_states)
        self.position_state_store = PositionStateStore()
        self.risk_state_store = RiskStateStore()
        self.broker_truth_store = BrokerTruthStore()
        self.idempotency_state_store = IdempotencyStateStore()
        self.dedicated_snapshot_state_provider = DedicatedStateStoreSnapshotProvider(
            instrument_universe_store=getattr(self, "instrument_universe_store", None),
            quote_state_store=self.quote_state_store,
            option_chain_state_store=self.option_chain_state_store,
            mtf_state_store=self.mtf_state_store,
            feature_state_store=self.feature_state_store,
            position_state_store=self.position_state_store,
            risk_state_store=self.risk_state_store,
            broker_truth_store=self.broker_truth_store,
            idempotency_state_store=self.idempotency_state_store,
        )
        self.snapshot_read_service = SnapshotReadService(
            self.dedicated_snapshot_state_provider,
            snapshot_ttl_ms=float(settings.get("snapshot_read.ttl_ms", 1000.0) or 1000.0),
            max_snapshot_read_ms=float(settings.get("snapshot_read.max_read_ms", 50.0) or 50.0),
        )
        self.api_repair_scheduler = ApiRepairScheduler(
            capacity=int(settings.get("api_repair.queue_capacity", 500) or 500),
            circuit_failure_threshold=int(settings.get("api_repair.circuit_failure_threshold", 3) or 3),
            circuit_cooldown_seconds=float(settings.get("api_repair.circuit_cooldown_seconds", 10.0) or 10.0),
            default_batch_window_ms=float(settings.get("api_repair.default_batch_window_ms", 25.0) or 25.0),
            max_batch_size=int(settings.get("api_repair.max_batch_size", 50) or 50),
            per_domain_rate_limit=int(settings.get("api_repair.per_domain_rate_limit", 60) or 60),
            rate_limit_window_seconds=float(settings.get("api_repair.rate_limit_window_seconds", 60.0) or 60.0),
        )
        if hasattr(self.quote_state_store, "attach_repair_scheduler"):
            self.quote_state_store.attach_repair_scheduler(self.api_repair_scheduler)
        if hasattr(self, "mtf_state_store") and hasattr(self.mtf_state_store, "attach_repair_scheduler"):
            self.mtf_state_store.attach_repair_scheduler(self.api_repair_scheduler)
        self.decision_request_coalescer = DecisionRequestCoalescer(
            max_completed=int(settings.get("decision_request_coalescer.max_completed", 256) or 256)
        )
        self._decision_request_tokens_by_decision_id: dict[str, DecisionRequestToken] = {}
        self.warm_state_preparation_worker = WarmStatePreparationWorker(
            snapshot_provider=self.snapshot_provider,
            state_store=self.versioned_state_store,
            prepared_state_builder=self._prepared_decision_state_from_bundle,
            settings=settings,
            mode_provider=lambda: TradingMode(self.settings.get("app.mode", "PAPER")),
            prepared_state_reader=self._prepared_decision_state_from_quote_state_store,
        )
        self._last_decision_snapshot_envelope: DecisionSnapshotEnvelope | None = None
        self._last_api_repair_submit_results: list[dict[str, Any]] = []
        self.risk = PreTradeRiskChecker(
            settings.get("risk.max_spread_pct", 1.2),
            settings.get("risk.min_liquidity_score", 50),
            settings.get("risk_reward.reject_below_rr", 1.2),
            settings.get("risk.max_abs_delta", 500.0),
            settings.get("risk.max_abs_gamma", 5.0),
            settings.get("risk.max_abs_vega", 5000.0),
            settings.get("risk.max_open_positions", 2),
            settings.get("risk.require_positive_margin", True),
        )

    def _on_quote_state_update_for_phase4_states(self, quote: Any) -> None:
        """Incrementally publish Candle/MTF/Feature states from quote events.

        Phase-4 contract: this subscriber is fed by QuoteStateStore after a
        WebSocket-first quote record is committed. It does not call Kite
        broker candle-history calls, does not perform REST repair, and does not block the
        current decision path.
        """
        try:
            candle_snapshot = self.candle_state_builder.on_quote_state_update(quote)
            if candle_snapshot is None:
                return
            mtf_snapshot = self.mtf_state_store.publish_from_candles(
                symbol=candle_snapshot.symbol,
                candle_builder=self.candle_state_builder,
                min_candles_by_tf={"1m": 1, "3m": 1, "5m": 1, "15m": 1, "30m": 1},
            )
            self.feature_state_store.publish_from_mtf(mtf_snapshot)
        except Exception:
            # Ingestion truth must not be broken by downstream feature listeners.
            return

    def prepare_warm_state(self, instrument: str, *, cycle_id: str = "", deadline_context: Any | None = None):
        return self.warm_state_preparation_worker.prepare_symbol(
            instrument,
            cycle_id=str(cycle_id or ""),
            deadline_context=deadline_context,
        )



    def _prepared_decision_state_from_quote_state_store(
        self,
        *,
        instrument: str,
        decision_id: str,
        mode: TradingMode,
        cycle_id: str = "",
        deadline_context: Any | None = None,
    ) -> tuple[dict[str, Any], LiveSnapshotBundle, dict[str, Any]]:
        """Build current-decision prepared state from WebSocket-first memory stores only.

        Phase-2 contract: scan-cycle warm preparation must not call Kite REST
        quote/historical APIs through LiveSnapshotProvider.  This reader uses
        already-published InstrumentUniverseStore + QuoteStateStore state and
        returns exact readiness/data-truth reasons when quote/depth is missing.
        """
        started = time.perf_counter()
        if deadline_context is not None:
            deadline_context.check("quote_state_prepared_state_read")
        universe_snapshot = None
        universe_payload: dict[str, Any] = {}
        universe_store = getattr(self, "instrument_universe_store", None)
        if universe_store is not None and hasattr(universe_store, "read"):
            try:
                universe_snapshot = universe_store.read(instrument)
                if universe_snapshot is not None and hasattr(universe_snapshot, "to_dict"):
                    universe_payload = dict(universe_snapshot.to_dict())
            except Exception as exc:
                universe_payload = {"readiness_state": "HALTED", "reason_codes": [f"INSTRUMENT_UNIVERSE_READ_FAILED:{exc!r}"]}
        selected_symbols, option_symbols = self._quote_state_symbols_from_universe(instrument, universe_snapshot)
        underlying_symbol = str(instrument or "").upper()
        quote_contract = self.quote_state_store.build_contract(
            symbol=underlying_symbol,
            underlying_tradingsymbol=underlying_symbol,
            option_tradingsymbols=option_symbols,
            selected_tradingsymbols=selected_symbols,
            current_decision=True,
        )
        selected_status = self._selected_leg_executable_status_from_quote_contract(quote_contract)
        option_chain_snapshot = None
        option_chain_fragment: dict[str, Any] = {}
        if getattr(self, "option_chain_state_store", None) is not None:
            # Phase-3 strict contract: current decision reads the existing
            # OptionChainStateStore snapshot only.  It must not assemble/rebuild
            # option-chain rows from QuoteStateStore during scan-cycle prep.
            option_chain_fragment = self.option_chain_state_store.prepared_state_fragment(underlying_symbol)
            option_chain_snapshot = option_chain_fragment.get("_prepared_option_chain_snapshot")
        option_rows = list(getattr(option_chain_snapshot, "strikes", ()) or []) if option_chain_snapshot is not None else []
        mtf_fragment: dict[str, Any] = {}
        feature_fragment: dict[str, Any] = {}
        mtf_payload: dict[str, Any] = {}
        if getattr(self, "mtf_state_store", None) is not None:
            mtf_fragment = self.mtf_state_store.prepared_state_fragment(underlying_symbol)
            mtf_snapshot = self.mtf_state_store.read(underlying_symbol) if hasattr(self.mtf_state_store, "read") else None
            if mtf_snapshot is not None:
                mtf_payload = {tf: [dict(row) for row in rows] for tf, rows in getattr(mtf_snapshot, "mtf", {}).items()}
        if getattr(self, "feature_state_store", None) is not None:
            feature_fragment = self.feature_state_store.prepared_state_fragment(underlying_symbol)
        underlying = quote_contract.underlying_quote
        reasons = list(quote_contract.data_quality_reason_codes or [])
        phase4_reason_codes = list((mtf_fragment.get("reason_codes") or [])) + list((feature_fragment.get("reason_codes") or []))
        phase4_hard_layers = list((mtf_fragment.get("hard_block_layers") or [])) + list((feature_fragment.get("hard_block_layers") or []))
        phase4_degraded_layers = list((mtf_fragment.get("degraded_layers") or [])) + list((feature_fragment.get("degraded_layers") or []))
        fatal: list[str] = []
        warnings: list[str] = []
        if phase4_hard_layers:
            fatal.extend(phase4_reason_codes or ["MTF_OR_FEATURE_STATE_NOT_READY"])
        elif phase4_degraded_layers:
            warnings.extend(phase4_reason_codes or ["MTF_OR_FEATURE_STATE_DEGRADED"])
        if not universe_payload:
            fatal.append("INSTRUMENT_UNIVERSE_STATE_MISSING")
        elif str(universe_payload.get("readiness_state") or "").upper() in {"HALTED", "PRESTART", "WARMING"}:
            fatal.extend(str(x) for x in universe_payload.get("reason_codes", []) or ["INSTRUMENT_UNIVERSE_NOT_TRADE_READY"])
        if selected_status.get("status") != "EXECUTABLE":
            fatal.extend(str(x) for x in selected_status.get("reason_codes", []) or ["SELECTED_LEG_QUOTE_DEPTH_NOT_EXECUTABLE"])
        if underlying is None:
            fatal.append("UNDERLYING_QUOTE_MISSING")
        spot = float(getattr(underlying, "ltp", 0.0) or universe_payload.get("selected_atm") or 0.0)
        max_age_s = float(selected_status.get("max_quote_age_seconds", 999999.0) or 999999.0)
        market = MarketSnapshot(
            timestamp=datetime.now(),
            instrument=underlying_symbol,
            spot_price=spot,
            future_price=spot,
            metadata={
                "source": "QUOTE_STATE_STORE",
                "quote_truth_status": quote_contract.readiness_state,
                "selected_leg_truth_status": selected_status.get("status"),
                "non_selected_row_truth_status": "DEGRADED_IF_MISSING",
                "snapshot_id": f"QS-{decision_id}",
                "quote_key": quote_contract.source_versions.get("quote_state_store", ""),
                "available_expiries": [universe_payload.get("selected_expiry") or universe_payload.get("nearest_expiry") or ""],
                "snapshot_stage_timings_ms": {
                    "scan_time_kite_quote_calls": 0.0,
                    "scan_time_historical_calls": 0.0,
                    "quote_store_read_ms": float(self.quote_state_store.metrics().get("quote_store_read_ms", 0.0) or 0.0),
                    "mtf_store_read_ms": float((mtf_fragment.get("runtime_proof_metrics") or {}).get("mtf_store_read_ms", 0.0) or 0.0),
                    "feature_store_read_ms": float((feature_fragment.get("runtime_proof_metrics") or {}).get("feature_store_read_ms", 0.0) or 0.0),
                },
            },
        )
        dq = DataQualityReport(
            approved=not fatal,
            source="QUOTE_STATE_STORE_WEBSOCKET_FIRST",
            feed_age_seconds=max_age_s,
            missing_fields=[],
            stale_symbols=[],
            warnings=warnings,
            fatal=list(dict.fromkeys([*fatal, *[r for r in reasons if "STALE" in str(r) or "MISSING" in str(r) or "NOT_CURRENT_DECISION" in str(r)]])),
            stage_timings_ms={
                "snapshot_provider.live_snapshot_total_ms": 0.0,
                "snapshot_provider.option_quote_fetch_ms": 0.0,
                "snapshot_provider.mtf_historical_fetch_ms": 0.0,
                "scan_time_kite_quote_calls": 0.0,
                "scan_time_historical_calls": 0.0,
                "quote_store_read_ms": float(self.quote_state_store.metrics().get("quote_store_read_ms", 0.0) or 0.0),
            },
            diagnostics={
                "selected_leg_executable_status": selected_status,
                "live_data_adapter_contract": quote_contract.to_dict(),
                "current_decision_waited_for_quote_repair": False,
                "scan_time_kite_quote_calls": 0,
                "quote_state_store_metrics": self.quote_state_store.metrics(),
                "instrument_universe_snapshot_version": universe_payload.get("universe_snapshot_version") or universe_payload.get("snapshot_version"),
                "phase4_hard_block_layers": list(dict.fromkeys(phase4_hard_layers)),
                "phase4_degraded_layers": list(dict.fromkeys(phase4_degraded_layers)),
                "phase4_reason_codes": list(dict.fromkeys(phase4_reason_codes)),
            },
        )
        bundle = LiveSnapshotBundle(
            market=market,
            option_rows=option_rows,
            expiry=str(universe_payload.get("selected_expiry") or universe_payload.get("nearest_expiry") or ""),
            source="QUOTE_STATE_STORE_WEBSOCKET_FIRST",
            data_quality=dq,
            mtf=mtf_payload,
        )
        state = self._prepared_decision_state_from_bundle(
            instrument=underlying_symbol,
            decision_id=decision_id,
            bundle=bundle,
            mode=mode,
        )
        state["selected_leg_executable_status"] = selected_status
        # Empty option rows are expected when the incremental OptionChainStateStore
        # has not published a snapshot yet.  Do not let legacy row-derived
        # selected-leg diagnostics override QuoteStateStore current-decision truth.
        state["reason_codes"] = [r for r in list(state.get("reason_codes") or []) if r not in {"SELECTED_LEG_QUOTE_MISSING", "OPTION_CHAIN_ROWS_MISSING"}]
        state["fatal_reason_codes"] = [r for r in list(state.get("fatal_reason_codes") or []) if r not in {"SELECTED_LEG_QUOTE_MISSING", "OPTION_CHAIN_ROWS_MISSING"}]
        if option_chain_fragment:
            self._merge_phase3_option_chain_fragment(state, option_chain_fragment)
        if mtf_fragment:
            self._merge_phase4_state_fragment(state, mtf_fragment)
        if feature_fragment:
            self._merge_phase4_state_fragment(state, feature_fragment)
        state.setdefault("data_source_summary", {})["warm_state_provider"] = "QuoteStateStore.current_decision_state"
        state["data_source_summary"]["option_chain_truth_source"] = "OptionChainStateStore" if option_chain_snapshot is not None else "OPTION_CHAIN_STATE_NOT_READY"
        state["data_source_summary"]["raw_option_rows_build_calls_in_scan"] = 0
        state["data_source_summary"]["legacy_live_snapshot_provider_called"] = False
        state["runtime_proof_metrics"]["scan_time_kite_quote_calls"] = 0
        state["runtime_proof_metrics"]["scan_time_historical_calls"] = 0
        state["runtime_proof_metrics"].setdefault("mtf_ready_by_tf", (mtf_fragment.get("runtime_proof_metrics") or {}).get("mtf_ready_by_tf", {}))
        state["runtime_proof_metrics"].setdefault("candle_builder_lag_ms_by_tf", (mtf_fragment.get("runtime_proof_metrics") or {}).get("candle_builder_lag_ms_by_tf", {}))
        state["runtime_proof_metrics"].setdefault("feature_store_read_ms", (feature_fragment.get("runtime_proof_metrics") or {}).get("feature_store_read_ms", 0.0))
        diagnostics = {
            "source": "QuoteStateStore.current_decision_state",
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 3),
            "quote_state_readiness": quote_contract.readiness_state,
            "selected_leg_status": selected_status.get("status"),
            "scan_time_kite_quote_calls": 0,
            "current_decision_waited_for_quote_repair": False,
            "legacy_live_snapshot_provider_called": False,
        }
        return state, bundle, diagnostics

    def _quote_state_symbols_from_universe(self, instrument: str, universe_snapshot: Any) -> tuple[list[str], list[str]]:
        """Read symbol lists from the prebuilt universe without building chain rows."""
        payload = universe_snapshot.to_dict() if universe_snapshot is not None and hasattr(universe_snapshot, "to_dict") else {}
        contracts = list(payload.get("contracts", []) or [])
        selected_symbols: list[str] = []
        option_symbols: list[str] = []
        selected_atm = self._float(payload.get("selected_atm"), 0.0)
        for contract in contracts:
            c = dict(contract or {})
            ts = str(c.get("tradingsymbol") or "").strip().upper()
            option_type = str(c.get("option_type") or "").upper()
            if not ts or option_type not in {"CE", "PE"}:
                continue
            option_symbols.append(ts)
            strike = self._float(c.get("strike"), 0.0)
            if bool(c.get("selected_leg")) or bool(c.get("required")) or (selected_atm and strike == selected_atm):
                selected_symbols.append(ts)
        return list(dict.fromkeys(selected_symbols)), list(dict.fromkeys(option_symbols))

    def _merge_phase3_option_chain_fragment(self, state: dict[str, Any], fragment: dict[str, Any]) -> None:
        """Merge OptionChainStateStore fragment without rebuilding option chain rows."""
        state.setdefault("state_versions", {}).update(dict(fragment.get("state_versions") or {}))
        state.setdefault("freshness_ages_ms", {}).update(dict(fragment.get("freshness_ages_ms") or {}))
        for key in ("missing_layers", "degraded_layers", "hard_block_layers", "reason_codes"):
            if fragment.get(key):
                state[key] = list(dict.fromkeys([*(state.get(key) or []), *list(fragment.get(key) or [])]))
        if fragment.get("option_chain_readiness"):
            state["option_chain_readiness"] = dict(fragment.get("option_chain_readiness") or {})
        if fragment.get("_prepared_option_chain_snapshot") is not None:
            state["_prepared_option_chain_snapshot"] = fragment.get("_prepared_option_chain_snapshot")
        state.setdefault("runtime_proof_metrics", {}).update(dict(fragment.get("runtime_proof_metrics") or {}))
        state.setdefault("data_source_summary", {}).update(dict(fragment.get("data_source_summary") or {}))

    def _merge_phase4_state_fragment(self, state: dict[str, Any], fragment: dict[str, Any]) -> None:
        """Merge Candle/MTF/Feature memory-store fragments without rebuilding/fetching."""
        state.setdefault("state_versions", {}).update(dict(fragment.get("state_versions") or {}))
        state.setdefault("freshness_ages_ms", {}).update(dict(fragment.get("freshness_ages_ms") or {}))
        state.setdefault("policy_config_model_versions", {}).update(dict(fragment.get("policy_config_model_versions") or {}))
        for key in ("missing_layers", "degraded_layers", "hard_block_layers", "reason_codes"):
            if fragment.get(key):
                state[key] = list(dict.fromkeys([*(state.get(key) or []), *list(fragment.get(key) or [])]))
        if fragment.get("mtf_readiness"):
            state["mtf_readiness"] = dict(fragment.get("mtf_readiness") or {})
        if fragment.get("feature_readiness"):
            state["feature_readiness"] = dict(fragment.get("feature_readiness") or {})
        state.setdefault("runtime_proof_metrics", {}).update(dict(fragment.get("runtime_proof_metrics") or {}))
        state.setdefault("data_source_summary", {}).update(dict(fragment.get("data_source_summary") or {}))
        state["readiness_state"] = "HARD_BLOCK" if state.get("hard_block_layers") else ("DEGRADED" if state.get("degraded_layers") else state.get("readiness_state", "READY"))

    def _latest_mtf_key(self, mtf: Any) -> str:
        try:
            parts = []
            for tf, candles in sorted((mtf or {}).items()):
                last = (candles or [])[-1] if candles else {}
                parts.append(f"{tf}:{last.get('date') or last.get('timestamp') or last.get('time') or len(candles or [])}")
            return "|".join(parts) or "NO_MTF"
        except Exception:
            return "MTF_UNKNOWN"

    def _atm_bucket(self, spot: Any, *, step: float = 50.0) -> str:
        try:
            val = float(spot or 0.0)
            if val <= 0:
                return "ATM_UNKNOWN"
            return str(int(round(val / step) * step))
        except Exception:
            return "ATM_UNKNOWN"

    def _stable_analysis_cache_key(self, *, instrument: str, expiry: str, spot: Any, mtf: Any, regime: Any = None) -> str:
        regime_part = "NO_REGIME"
        if regime is not None:
            regime_part = str(getattr(getattr(regime, "primary_regime", None), "value", getattr(regime, "primary_regime", "NO_REGIME")))
        return f"{instrument}:{expiry}:{self._atm_bucket(spot)}:{regime_part}:{self._latest_mtf_key(mtf)}"

    def _instrument_universe_prepared_state(self, instrument: str) -> dict[str, Any]:
        """Read prebuilt instrument-universe state without building/resolving instruments.

        Phase-1 contract: the decision pipeline may read an already published
        universe snapshot version, but it must not build/resolve expiry-token
        structures in the hot path.  Runtime preparation owns publication.
        """
        store = getattr(self, "instrument_universe_store", None)
        snapshot = None
        read_ms = 0.0
        started = time.perf_counter()
        if store is not None and hasattr(store, "read"):
            try:
                snapshot = store.read(instrument)
            except Exception:
                snapshot = None
        read_ms = round((time.perf_counter() - started) * 1000.0, 3)
        if snapshot is None:
            return {
                "status": "MISSING",
                "snapshot": {},
                "snapshot_version": "INSTRUMENT_UNIVERSE_MISSING",
                "subscription_plan_version": "SUBSCRIPTION_PLAN_MISSING",
                "readiness_state": "TRADE_BLOCKED_CRITICAL_STATE_MISSING",
                "missing_layers": ["instrument_universe"],
                "hard_block_layers": ["instrument_universe"],
                "degraded_layers": [],
                "reason_codes": ["INSTRUMENT_UNIVERSE_NOT_PREPARED_BEFORE_DECISION"],
                "read_latency_ms": read_ms,
                "scan_time_instrument_resolve_calls": 0,
                "subscription_health_status": "NOT_PLANNED",
            }
        payload = snapshot.to_dict() if hasattr(snapshot, "to_dict") else dict(snapshot or {})
        state = str(payload.get("readiness_state") or "UNKNOWN").upper()
        reasons = [str(x) for x in (payload.get("reason_codes") or []) if str(x)]
        hard_states = {"HALTED", "PRESTART"}
        warming_states = {"WARMING"}
        hard = ["instrument_universe"] if state in hard_states else []
        degraded = ["instrument_universe"] if state in warming_states or state == "DEGRADED" else []
        readiness = "READY"
        if hard:
            readiness = "TRADE_BLOCKED_CRITICAL_STATE_MISSING"
        elif degraded:
            readiness = "READY_DEGRADED"
        return {
            "status": "READY" if not hard else "BLOCK",
            "snapshot": payload,
            "snapshot_version": str(payload.get("universe_snapshot_version") or payload.get("snapshot_version") or ""),
            "subscription_plan_version": str(payload.get("subscription_plan_version") or ""),
            "readiness_state": readiness,
            "missing_layers": [],
            "hard_block_layers": hard,
            "degraded_layers": degraded,
            "reason_codes": reasons or ["INSTRUMENT_UNIVERSE_READY"],
            "read_latency_ms": read_ms,
            "scan_time_instrument_resolve_calls": int(payload.get("scan_time_instrument_resolve_calls", 0) or 0),
            "subscription_health_status": str(payload.get("subscription_health_status") or "UNKNOWN"),
        }

    def _prepared_decision_state_from_bundle(self, *, instrument: str, decision_id: str, bundle: Any, mode: TradingMode) -> dict[str, Any]:
        market = getattr(bundle, "market", None)
        metadata = dict(getattr(market, "metadata", {}) or {})
        dq = getattr(bundle, "data_quality", None)
        option_rows = list(getattr(bundle, "option_rows", []) or [])
        mtf = dict(getattr(bundle, "mtf", {}) or {})
        dq_approved = bool(getattr(dq, "approved", False))
        fatal = [str(x) for x in list(getattr(dq, "fatal", []) or []) if str(x)]
        missing_fields = [str(x) for x in list(getattr(dq, "missing_fields", []) or []) if str(x)]
        stale_rows = list((getattr(dq, "diagnostics", {}) or {}).get("stale_quote_rows", []) or [])
        selected_leg_status = self._selected_leg_executable_status_from_rows(option_rows)
        instrument_universe_state = self._instrument_universe_prepared_state(instrument)
        live_data_contract = self._quote_state_contract_for_current_decision(
            instrument=instrument,
            option_rows=option_rows,
            market=market,
        )
        live_data_contract_payload = live_data_contract.to_dict()
        selected_from_quote_state = self._selected_leg_executable_status_from_quote_contract(live_data_contract)
        # Phase-2 contract: selected executable bid/ask/depth truth for current
        # decisions comes from QuoteStateStore memory, not option_rows produced by
        # LiveSnapshotProvider.  Row-derived status is retained only as diagnostics.
        # Legacy invariant reason retained for audit/search compatibility:
        # "LIVE_DATA_ADAPTER_SELECTED_LEG_INVARIANT_BLOCK"
        selected_leg_status = selected_from_quote_state
        prepared_chain = None
        chain_prepare_status = "NOT_PREPARED"
        chain_prepare_reason = ""
        option_chain_store = getattr(self, "option_chain_state_store", None)
        if option_chain_store is not None and hasattr(option_chain_store, "read"):
            prepared_chain = option_chain_store.read(instrument)
            if prepared_chain is not None:
                chain_prepare_status = "PREPARED_FROM_OPTION_CHAIN_STATE_STORE"
        if prepared_chain is None:
            chain_prepare_status = "OPTION_CHAIN_STATE_NOT_READY"
            chain_prepare_reason = "OPTION_CHAIN_STATE_STORE_MISSING_OR_EMPTY"
        missing_layers: list[str] = []
        degraded_layers: list[str] = []
        hard_layers: list[str] = []
        reasons: list[str] = []
        if instrument_universe_state.get("hard_block_layers"):
            hard_layers.extend(str(x) for x in instrument_universe_state.get("hard_block_layers", []) or [])
            reasons.extend(str(x) for x in instrument_universe_state.get("reason_codes", []) or [])
        if instrument_universe_state.get("missing_layers"):
            missing_layers.extend(str(x) for x in instrument_universe_state.get("missing_layers", []) or [])
        if instrument_universe_state.get("degraded_layers"):
            degraded_layers.extend(str(x) for x in instrument_universe_state.get("degraded_layers", []) or [])
            reasons.extend(str(x) for x in instrument_universe_state.get("reason_codes", []) or [])
        if not dq_approved:
            hard_layers.append("quote")
            reasons.extend(fatal or ["DATA_QUALITY_NOT_APPROVED"])
        if missing_fields:
            missing_layers.extend(missing_fields)
            reasons.extend(f"MISSING_{str(x).upper()}" for x in missing_fields)
        if stale_rows:
            degraded_layers.append("selected_leg_quote_depth" if selected_leg_status.get("status") != "EXECUTABLE" else "non_selected_quote_rows")
        if not option_rows:
            missing_layers.append("option_chain")
            hard_layers.append("option_chain")
            reasons.append("OPTION_CHAIN_ROWS_MISSING")
        elif prepared_chain is None:
            missing_layers.append("option_chain")
            hard_layers.append("option_chain")
            reasons.append("OPTION_CHAIN_PREPARED_SNAPSHOT_MISSING")
        if not mtf:
            degraded_layers.append("candles")
            reasons.append("MTF_CANDLES_MISSING_OR_NOT_PREPARED")
        if selected_leg_status.get("status") != "EXECUTABLE":
            hard_layers.append("selected_leg_quote_depth")
            reasons.extend(str(x) for x in selected_leg_status.get("reason_codes", []) or [])

        quote_age_seconds = float(getattr(dq, "feed_age_seconds", 999999.0) or 999999.0)
        max_selected_age = float(selected_leg_status.get("max_quote_age_seconds", quote_age_seconds) or quote_age_seconds)
        state_versions = {
            "instrument_universe": instrument_universe_state.get("snapshot_version") or "INSTRUMENT_UNIVERSE_NOT_READY",
            "quote": (live_data_contract.source_versions or {}).get("quote_state_store") or metadata.get("quote_key") or metadata.get("quote_truth_status") or metadata.get("snapshot_id") or getattr(bundle, "source", "UNKNOWN"),
            "option_chain": f"{getattr(bundle, 'expiry', '')}:{len(option_rows)}:{metadata.get('option_static_template_status', '')}",
            "candles": self._latest_mtf_key(mtf),
            "features": metadata.get("schema_version") or "runtime_features_pending",
            "risk": "PRE_STRATEGY_PENDING",
            "position": "PRE_STRATEGY_PENDING",
            "broker_truth": "PRE_ORDER_PENDING" if mode in {TradingMode.PAPER, TradingMode.LIVE} else "READ_ONLY",
        }
        prepared_state = {
            "snapshot_id": f"SNAP-{decision_id}",
            "decision_id": decision_id,
            "cycle_id": str(getattr(self, "current_scan_cycle_id", "") or ""),
            "state_versions": state_versions,
            "freshness_ages_ms": {
                "instrument_universe_age_ms": 0.0,
                "quote_age_ms": round(quote_age_seconds * 1000.0, 3),
                "selected_leg_age_ms": round(max_selected_age * 1000.0, 3),
                "option_chain_age_ms": round(quote_age_seconds * 1000.0, 3),
                "candle_5m_age_ms": self._latest_candle_age_ms(mtf),
                "broker_truth_age_ms": 0.0,
                "position_age_ms": 0.0,
            },
            "selected_leg_executable_status": selected_leg_status,
            "live_data_adapter_contract": live_data_contract_payload,
            "live_data_adapter_readiness": {
                "status": live_data_contract.readiness_state,
                "selected_legs_executable": live_data_contract.selected_legs_executable,
                "reason_codes": list(live_data_contract.data_quality_reason_codes),
                "source": "live_data_adapter_contract",
            },
            "instrument_universe_readiness": {
                "status": instrument_universe_state.get("readiness_state"),
                "snapshot_version": instrument_universe_state.get("snapshot_version"),
                "subscription_plan_version": instrument_universe_state.get("subscription_plan_version"),
                "subscription_health_status": instrument_universe_state.get("subscription_health_status"),
                "reason_codes": list(instrument_universe_state.get("reason_codes", []) or []),
                "scan_time_instrument_resolve_calls": int(instrument_universe_state.get("scan_time_instrument_resolve_calls", 0) or 0),
                "read_latency_ms": instrument_universe_state.get("read_latency_ms", 0.0),
                "source": "InstrumentUniverseStore.read",
            },
            "instrument_universe_snapshot": instrument_universe_state.get("snapshot", {}),
            "spread_slippage_readiness": {
                "status": "READY" if selected_leg_status.get("status") == "EXECUTABLE" else "BLOCK",
                "source": "selected_leg_bid_ask_depth",
            },
            "mtf_readiness": {
                "status": "READY" if mtf else "DEGRADED",
                "timeframes_present": sorted(str(k) for k in mtf.keys()),
                "source": "prepared_mtf_state",
            },
            "risk_readiness": {
                "status": "READY",
                "stage": "PRE_ORDER_GATE_PENDING",
                "source": "risk_gateway_downstream",
            },
            "broker_truth_readiness": {
                "status": "READY" if mode == TradingMode.PAPER else ("PENDING" if self.broker is not None else "READ_ONLY"),
                "mode": mode.value if hasattr(mode, "value") else str(mode),
                "source": "broker_truth_gate_downstream",
            },
            "idempotency_readiness": {
                "status": "READY",
                "source": "order_lifecycle_intent_guard_downstream",
                "duplicate_order_shortcut_allowed": False,
            },
            "readiness_state": "HARD_BLOCK" if hard_layers or missing_layers else ("DEGRADED" if degraded_layers else "READY"),
            "missing_layers": list(dict.fromkeys(missing_layers)),
            "degraded_layers": list(dict.fromkeys(degraded_layers)),
            "hard_block_layers": list(dict.fromkeys(hard_layers)),
            "reason_codes": list(dict.fromkeys(reasons)),
            "policy_config_model_versions": {
                "schema": "decision_snapshot_envelope.v1",
                "mode": mode.value if hasattr(mode, "value") else str(mode),
                "data_source": getattr(bundle, "source", "UNKNOWN"),
            },
            "runtime_proof_metrics": {
                "scan_time_kite_quote_calls": 0,
                "scan_time_historical_calls": 0,
                "scan_time_full_option_chain_rebuilds": 0,
                "decision_hot_path_file_writes": 0,
                "decision_hot_path_dashboard_writes": 0,
            },
            "data_source_summary": {
                "source": getattr(bundle, "source", "UNKNOWN"),
                "decision_quote_truth_source": "QuoteStateStore",
                "quote_state_store_version": (live_data_contract.source_versions or {}).get("quote_state_store", ""),
                "quote_state_metrics": self._quote_state_metrics(),
                "current_decision_waited_for_quote_repair": False,
                "market_source": metadata.get("source", ""),
                "quote_truth_status": metadata.get("quote_truth_status", "UNKNOWN"),
                "selected_leg_truth_status": metadata.get("selected_leg_truth_status", "UNKNOWN"),
                "non_selected_row_truth_status": metadata.get("non_selected_row_truth_status", "UNKNOWN"),
                "stage_timings_ms": dict(getattr(dq, "stage_timings_ms", {}) or {}),
                "instrument_universe_snapshot_version": instrument_universe_state.get("snapshot_version"),
                "subscription_plan_version": instrument_universe_state.get("subscription_plan_version"),
                "subscription_health_status": instrument_universe_state.get("subscription_health_status"),
                "scan_time_instrument_resolve_calls": int(instrument_universe_state.get("scan_time_instrument_resolve_calls", 0) or 0),
                "repair_wait_policy": "CURRENT_DECISION_NEVER_WAITS_FOR_REPAIR",
                "live_data_adapter_readiness": live_data_contract.readiness_state,
                "prepared_option_chain_snapshot_status": chain_prepare_status,
                "prepared_option_chain_snapshot_reason": chain_prepare_reason,
            },
        }
        if prepared_chain is not None:
            prepared_state["_prepared_option_chain_snapshot"] = prepared_chain
        return prepared_state

    def _selected_tradingsymbols_from_rows(self, option_rows: list[dict[str, Any]]) -> list[str]:
        selected: list[str] = []
        rows = [r for r in option_rows if str(r.get("selection_role") or r.get("row_role") or "").upper() in {"SELECTED", "ATM", "CANDIDATE"}]
        if not rows:
            rows = list(option_rows or [])[:2]
        for row in rows[:4]:
            for key in ("ce_tradingsymbol", "pe_tradingsymbol", "tradingsymbol"):
                value = str(row.get(key) or "").strip().upper()
                if value:
                    selected.append(value)
        return list(dict.fromkeys(selected))

    def _option_tradingsymbols_from_rows(self, option_rows: list[dict[str, Any]]) -> list[str]:
        symbols: list[str] = []
        for row in option_rows or []:
            for key in ("ce_tradingsymbol", "pe_tradingsymbol", "tradingsymbol"):
                value = str(row.get(key) or "").strip().upper()
                if value:
                    symbols.append(value)
        return list(dict.fromkeys(symbols))

    def _quote_state_contract_for_current_decision(self, *, instrument: str, option_rows: list[dict[str, Any]], market: Any) -> LiveDataAdapterContract:
        store = getattr(self, "quote_state_store", None)
        if store is None or not hasattr(store, "build_contract"):
            return live_data_adapter_contract_from_option_rows(
                symbol=instrument,
                option_rows=[],
                market_row={},
                source_type=MarketDataSourceType.UNKNOWN,
            )
        selected_symbols = self._selected_tradingsymbols_from_rows(option_rows)
        option_symbols = self._option_tradingsymbols_from_rows(option_rows)
        return store.build_contract(
            symbol=instrument,
            underlying_tradingsymbol=str(instrument or "").upper(),
            option_tradingsymbols=option_symbols,
            selected_tradingsymbols=selected_symbols,
            current_decision=True,
        )

    def _selected_leg_executable_status_from_quote_contract(self, contract: LiveDataAdapterContract) -> dict[str, Any]:
        legs = []
        reasons: list[str] = list(contract.data_quality_reason_codes or [])
        max_age_ms = 0.0
        for leg in dict(contract.selected_legs or {}).values():
            payload = leg.to_dict() if hasattr(leg, "to_dict") else dict(leg or {})
            identity = payload.get("identity") if isinstance(payload.get("identity"), dict) else {}
            age = float(payload.get("freshness_age_ms") or 0.0)
            max_age_ms = max(max_age_ms, age)
            reasons.extend(str(x) for x in payload.get("reason_codes", []) or [])
            legs.append({
                "side": payload.get("side", ""),
                "tradingsymbol": identity.get("tradingsymbol", payload.get("leg_key", "")),
                "instrument_token": identity.get("instrument_token", ""),
                "bid": payload.get("bid"),
                "ask": payload.get("ask"),
                "bid_qty": payload.get("bid_qty"),
                "ask_qty": payload.get("ask_qty"),
                "quote_age_seconds": round(age / 1000.0, 3),
                "depth_status": "OK" if payload.get("executable") else "BLOCK",
                "source_type": payload.get("source_type", "UNKNOWN"),
                "status": "EXECUTABLE" if payload.get("executable") else "BLOCK",
            })
        executable_all = bool(legs) and contract.selected_legs_executable and contract.readiness_state == "READY"
        if not legs and not reasons:
            reasons.append("SELECTED_LEG_QUOTE_MISSING")
        if contract.readiness_state != "READY" and not reasons:
            reasons.append("QUOTE_STATE_STORE_NOT_READY")
        return {
            "status": "EXECUTABLE" if executable_all else "BLOCK",
            "executable": executable_all,
            "legs": legs,
            "max_quote_age_seconds": round(max_age_ms / 1000.0, 3) if legs else 999999.0,
            "reason_codes": list(dict.fromkeys(reasons)),
            "ltp_used_as_executable_price": False,
            "source": "QuoteStateStore",
            "current_decision_waited_for_quote_repair": False,
        }

    def _quote_state_metrics(self) -> dict[str, Any]:
        store = getattr(self, "quote_state_store", None)
        metrics = getattr(store, "metrics", None)
        if callable(metrics):
            try:
                return dict(metrics())
            except Exception as exc:
                return {"quote_state_metrics_error": repr(exc), "scan_time_kite_quote_calls": 0, "current_decision_waited_for_quote_repair": False}
        return {"quote_state_store_attached": False, "scan_time_kite_quote_calls": 0, "current_decision_waited_for_quote_repair": False}

    def _selected_leg_executable_status_from_rows(self, option_rows: list[dict[str, Any]]) -> dict[str, Any]:
        selected_rows = [r for r in option_rows if str(r.get("selection_role") or r.get("row_role") or "").upper() in {"SELECTED", "ATM", "CANDIDATE"}]
        if not selected_rows:
            selected_rows = option_rows[:2] if option_rows else []
        leg_details: list[dict[str, Any]] = []
        reasons: list[str] = []
        max_age = 0.0
        for row in selected_rows[:4]:
            for side in ("ce", "pe"):
                symbol = row.get(f"{side}_tradingsymbol")
                if not symbol and side == "pe" and not row.get("pe_ltp"):
                    continue
                bid = self._float(row.get(f"{side}_bid"))
                ask = self._float(row.get(f"{side}_ask"))
                bid_qty = self._int(row.get(f"{side}_bid_qty"))
                ask_qty = self._int(row.get(f"{side}_ask_qty"))
                age = self._float(row.get(f"{side}_quote_freshness"), 999999.0)
                max_age = max(max_age, age)
                depth_status = str(row.get(f"{side}_depth_status") or "").upper()
                executable = bid > 0 and ask > 0 and ask >= bid and bid_qty > 0 and ask_qty > 0
                if not executable:
                    reasons.append(f"{side.upper()}_SELECTED_LEG_NOT_EXECUTABLE_BID_ASK_DEPTH")
                leg_details.append({
                    "side": side.upper(),
                    "tradingsymbol": symbol or "",
                    "instrument_token": row.get(f"{side}_instrument_token"),
                    "bid": bid,
                    "ask": ask,
                    "bid_qty": bid_qty,
                    "ask_qty": ask_qty,
                    "quote_age_seconds": age,
                    "depth_status": depth_status or "UNKNOWN",
                    "status": "EXECUTABLE" if executable else "BLOCK",
                })
        executable_all = bool(leg_details) and all(x.get("status") == "EXECUTABLE" for x in leg_details)
        return {
            "status": "EXECUTABLE" if executable_all else "BLOCK",
            "executable": executable_all,
            "legs": leg_details,
            "max_quote_age_seconds": max_age if leg_details else 999999.0,
            "reason_codes": list(dict.fromkeys(reasons or ([] if executable_all else ["SELECTED_LEG_EVIDENCE_MISSING"]))),
            "ltp_used_as_executable_price": False,
        }

    def _latest_candle_age_ms(self, mtf: dict[str, Any]) -> float:
        if not mtf:
            return 999999000.0
        newest: datetime | None = None
        for candles in mtf.values():
            for row in list(candles or [])[-2:]:
                raw = row.get("timestamp") or row.get("time") or row.get("date")
                try:
                    dt = raw if isinstance(raw, datetime) else datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                except Exception:
                    continue
                if newest is None or dt > newest:
                    newest = dt
        if newest is None:
            return 999999000.0
        now = datetime.now(newest.tzinfo) if newest.tzinfo else datetime.now()
        return round(max(0.0, (now - newest).total_seconds() * 1000.0), 3)

    def _float(self, value: Any, default: float = 0.0) -> float:
        try:
            if value in (None, "", "None", "null"):
                return default
            return float(value)
        except Exception:
            return default

    def _int(self, value: Any, default: int = 0) -> int:
        try:
            if value in (None, "", "None", "null"):
                return default
            return int(float(value))
        except Exception:
            return default

    def _schedule_snapshot_repairs(self, envelope: DecisionSnapshotEnvelope, *, bundle: Any) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        symbol = envelope.symbol
        reasons = set(str(x).upper() for x in envelope.reason_codes)
        layers = set(str(x).lower() for x in (*envelope.missing_layers, *envelope.degraded_layers, *envelope.hard_block_layers))
        source = str(getattr(bundle, "source", "UNKNOWN") or "UNKNOWN")
        requests: list[ApiRepairRequest] = []
        if "broker_truth" in layers:
            requests.append(ApiRepairRequest(
                priority=ApiRepairPriority.P0_BROKER_ORDER_TRUTH,
                domain="BROKER_TRUTH",
                repair_kind="BROKER_ORDER_POSITION_SYNC",
                dedupe_key=f"{symbol}:BROKER_TRUTH",
                payload={"symbol": symbol, "source": source},
                timeout_ms=750,
                max_retries=2,
            ))
        if "selected_leg_quote_depth" in layers or any("SELECTED_LEG" in r for r in reasons):
            requests.append(ApiRepairRequest(
                priority=ApiRepairPriority.P1_SELECTED_LEG_QUOTE_DEPTH,
                domain="QUOTE_DEPTH",
                repair_kind="SELECTED_LEG_QUOTE_DEPTH_REPAIR",
                dedupe_key=f"{symbol}:SELECTED_LEG:{envelope.snapshot_id}",
                payload={"symbol": symbol, "source": source, "snapshot_id": envelope.snapshot_id},
                timeout_ms=500,
                max_retries=1,
            ))
        if "option_chain" in layers:
            requests.append(ApiRepairRequest(
                priority=ApiRepairPriority.P2_OPTION_CHAIN_COVERAGE,
                domain="OPTION_CHAIN",
                repair_kind="OPTION_CHAIN_COVERAGE_REPAIR",
                dedupe_key=f"{symbol}:OPTION_CHAIN",
                payload={"symbol": symbol, "source": source},
                timeout_ms=750,
                max_retries=1,
            ))
        if "candles" in layers or "mtf" in layers:
            requests.append(ApiRepairRequest(
                priority=ApiRepairPriority.P3_HISTORICAL_MTF_BACKFILL,
                domain="MTF_BACKFILL",
                repair_kind="HISTORICAL_MTF_REPAIR",
                dedupe_key=f"{symbol}:MTF",
                payload={"symbol": symbol, "source": source},
                timeout_ms=1200,
                max_retries=1,
            ))
        for req in requests:
            try:
                results.append(self.api_repair_scheduler.submit(req).to_dict())
            except Exception as exc:
                results.append({
                    "accepted": False,
                    "reason": f"REPAIR_SUBMIT_ERROR:{exc!r}",
                    "dedupe_key": req.dedupe_key,
                    "priority": req.priority.name,
                    "current_decision_waits_for_repair": False,
                })
        return results

    def _strategy_blocker_breakdown(self, candidates: list[Any], attempt_reasons: list[str] | None = None) -> dict[str, Any]:
        rows = []
        counts = {
            "rejected_by_liquidity": 0, "rejected_by_rr": 0, "rejected_by_expiry": 0, "rejected_by_premium": 0,
            "rejected_by_prediction": 0, "rejected_by_entry_timing": 0, "rejected_by_data_truth": 0, "rejected_by_risk": 0,
            "rejected_by_regime": 0, "rejected_by_mtf": 0, "rejected_by_greeks": 0,
        }
        best_score = None
        near_miss = ""
        for c in candidates or []:
            name = str(getattr(getattr(c, "profile", None), "name", "UNKNOWN"))
            score = float(getattr(c, "score", 0.0) or 0.0)
            if best_score is None or score > best_score:
                best_score = score
                near_miss = name
            text = " ".join([str(getattr(c, "primary_reject_reason", "") or ""), str(getattr(c, "human_explanation", "") or ""), " ".join(map(str, getattr(c, "secondary_reject_reasons", []) or []))]).lower()
            if "liquidity" in text or "depth" in text: counts["rejected_by_liquidity"] += 1
            if "rr" in text or "risk/reward" in text: counts["rejected_by_rr"] += 1
            if "expiry" in text or "term" in text: counts["rejected_by_expiry"] += 1
            if "premium" in text: counts["rejected_by_premium"] += 1
            if "prediction" in text: counts["rejected_by_prediction"] += 1
            if "entry" in text or "candle" in text: counts["rejected_by_entry_timing"] += 1
            if "data" in text or "unsafe" in text: counts["rejected_by_data_truth"] += 1
            if "risk" in text or "capital" in text: counts["rejected_by_risk"] += 1
            if "regime" in text or "chop" in text: counts["rejected_by_regime"] += 1
            if "mtf" in text or "timeframe" in text: counts["rejected_by_mtf"] += 1
            if "greek" in text or "delta" in text or "gamma" in text: counts["rejected_by_greeks"] += 1
            rows.append({"strategy": name, "score": score, "primary_reject_reason": getattr(c, "primary_reject_reason", "") or "NOT_AVAILABLE", "stage": getattr(c, "rejection_stage", "") or "NOT_AVAILABLE"})
        top = max(counts, key=lambda k: counts[k]) if counts else "NOT_AVAILABLE"
        return {
            "candidate_count": len(candidates or []),
            "executable_count": sum(1 for c in candidates or [] if str(getattr(c, "eligibility_status", "")).upper() == "ELIGIBLE"),
            **counts,
            "best_candidate_score": best_score if best_score is not None else "NOT_AVAILABLE",
            "near_miss_strategy": near_miss or "NOT_AVAILABLE",
            "near_miss_reason": (attempt_reasons or ["NOT_AVAILABLE"])[0] if (attempt_reasons or []) else "NOT_AVAILABLE",
            "top_blocker_category": top if counts.get(top, 0) > 0 else "NOT_AVAILABLE",
            "blocker_summary": "; ".join((attempt_reasons or [])[:6]) or "NOT_AVAILABLE",
            "blocker_details_by_strategy": rows,
            "schema_version": "v11_28_141",
        }

    def _fast_executable_strategy_profiles(self, profiles: list[Any], mode: Any) -> tuple[list[Any], list[str]]:
        configured_execution = self.settings.get("strategy.execution_enabled", None)
        if not configured_execution:
            configured_execution = self.settings.get("strategy.executable.enabled", [])
        execution_enabled = set(str(x).lower() for x in (configured_execution or []))
        research_only = set(str(x).lower() for x in (self.settings.get("strategy.research_only", []) or []))
        default_executable = {"bull_call_spread", "bear_put_spread", "debit_spread_momentum", "iron_condor"}
        allowed = execution_enabled or default_executable
        out = []
        skipped = []
        for p in profiles or []:
            name = str(getattr(p, "name", "") or "").lower()
            if not name:
                continue
            if name in research_only or name not in allowed:
                skipped.append(name)
                continue
            out.append(p)
        market_fast = bool(self.settings.get("performance.market_fast_mode", True))
        if market_fast:
            max_profiles = int(self.settings.get("performance.market_fast_max_strategy_profiles", 0) or 0)
            if max_profiles > 0 and len(out) > max_profiles:
                skipped.extend([f"{getattr(p, 'name', '')}:MARKET_FAST_PROFILE_CAP" for p in out[max_profiles:]])
                out = out[:max_profiles]
        return (out or list(profiles or [])[:4], skipped)

    def _budget_cap_strategy_profiles(self, profiles: list[Any], deadline_context: Any | None) -> tuple[list[Any], list[str], dict[str, Any]]:
        if not bool(self.settings.get("performance.market_fast_mode", True)):
            return profiles, [], {}
        remaining_ms = self._deadline_remaining_ms(deadline_context)
        if remaining_ms is None:
            return profiles, [], {}
        min_remaining_ms = float(self.settings.get("performance.strategy_score_min_remaining_ms", 1200) or 1200)
        if remaining_ms >= min_remaining_ms:
            return profiles, [], {}
        cap = max(1, int(self.settings.get("performance.market_fast_strategy_low_budget_cap", 3) or 3))
        if len(profiles or []) <= cap:
            return profiles, [], {}
        kept = list(profiles or [])[:cap]
        skipped = [f"{getattr(p, 'name', '')}:LOW_SCAN_BUDGET_PROFILE_CAP" for p in list(profiles or [])[cap:]]
        meta = {
            "reason": "LOW_SCAN_BUDGET_PROFILE_CAP",
            "remaining_ms": round(float(remaining_ms or 0.0), 3),
            "min_remaining_ms": round(float(min_remaining_ms or 0.0), 3),
            "cap": cap,
            "original_count": len(profiles or []),
            "kept_count": len(kept),
        }
        return kept, skipped, meta

    def _deadline_remaining_ms(self, deadline_context: Any | None) -> float | None:
        if deadline_context is None or not hasattr(deadline_context, "remaining_ms"):
            return None
        try:
            return float(deadline_context.remaining_ms())
        except Exception:
            return None

    def _optional_layer_min_remaining_ms(self, stage: str) -> float:
        stage_name = str(stage or "").strip()
        market_fast = bool(self.settings.get("performance.market_fast_mode", True))
        defaults = {
            "greeks_surface": 4800.0,
            "event_context": 4400.0,
            "volatility": 4000.0,
            "chart_intelligence": 3600.0,
            "professional_context": 3200.0,
            "market_prediction": 2800.0,
        }
        raw = self.settings.get(f"performance.optional_layer_min_remaining_ms.{stage_name}", None)
        if raw is None:
            raw = self.settings.get("performance.optional_layer_min_remaining_ms", None)
            if isinstance(raw, dict):
                raw = raw.get(stage_name, raw.get("default", None))
        if raw is None:
            raw = defaults.get(stage_name, 1200.0) if market_fast else 0.0
        try:
            return max(0.0, float(raw))
        except Exception:
            return defaults.get(stage_name, 1200.0) if market_fast else 0.0

    def _optional_layer_budget_skip(self, stage: str, deadline_context: Any | None) -> tuple[bool, dict[str, Any]]:
        if not bool(self.settings.get("runtime.advanced_layers_non_blocking", True)):
            return False, {}
        if not bool(self.settings.get("performance.optional_layer_budget_guard_enabled", True)):
            return False, {}
        remaining_ms = self._deadline_remaining_ms(deadline_context)
        min_remaining_ms = self._optional_layer_min_remaining_ms(stage)
        if remaining_ms is None or min_remaining_ms <= 0:
            return False, {}
        if remaining_ms >= min_remaining_ms:
            return False, {}
        reason = (
            f"{str(stage).upper()}_SKIPPED_LOW_SCAN_BUDGET "
            f"remaining_ms={remaining_ms:.1f} min_remaining_ms={min_remaining_ms:.1f}"
        )
        return True, {
            "skipped": True,
            "skip_reason": "LOW_SCAN_BUDGET",
            "stage": str(stage),
            "remaining_ms": round(remaining_ms, 3),
            "min_remaining_ms": round(min_remaining_ms, 3),
            "reason": reason,
        }

    def _neutral_greeks_surface(self, instrument: str, market: Any, reason: str) -> GreeksSurfaceSnapshot:
        spot = float(getattr(market, "spot_price", 0.0) or 0.0)
        future = float(getattr(market, "future_price", spot) or spot)
        return GreeksSurfaceSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            spot_reference=spot,
            forward_reference=future,
            quality_score=50.0,
            warnings=[reason],
        )

    def _neutral_event_context(self, reason: str) -> NewsEventSnapshot:
        return NewsEventSnapshot(
            timestamp=datetime.now(),
            high_impact_nearby=False,
            event_score=50.0,
            active_events=[],
            headline_risk=0.0,
        )

    def _neutral_volatility_report(self, instrument: str, market: Any, reason: str, metadata: dict[str, Any] | None = None) -> VolatilityIntelligenceSnapshot:
        spot = float(getattr(market, "spot_price", 0.0) or 0.0)
        fallback_iv = float(self.settings.get("greeks.fallback_iv", 0.18) or 0.18)
        expected_move_pct = 0.0
        return VolatilityIntelligenceSnapshot(
            timestamp=datetime.now().isoformat(),
            instrument=instrument,
            spot=spot,
            approved=True,
            status="DEGRADED_LOW_SCAN_BUDGET",
            severity="WARNING",
            vol_risk="UNKNOWN",
            vol_regime="NEUTRAL",
            volatility_score=50.0,
            atm_iv=fallback_iv,
            iv_rank=50.0,
            iv_percentile=50.0,
            realized_vol=fallback_iv,
            implied_realized_spread=0.0,
            expected_move_pct=expected_move_pct,
            expected_move_low=spot,
            expected_move_high=spot,
            put_skew=0.0,
            call_skew=0.0,
            term_structure_state="UNKNOWN",
            vol_crush_probability=0.0,
            surface_anomaly_score=0.0,
            strategy_recommendation="USE_CORE_EXECUTION_GATES",
            primary_reason=reason,
            reasons=[reason],
            warnings=[reason],
            diagnostics={"non_blocking_budget_guard": metadata or {}},
        )

    def _neutral_chart_snapshot(self, instrument: str, reason: str, metadata: dict[str, Any] | None = None) -> ChartIntelligenceSnapshot:
        return ChartIntelligenceSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            final_direction="NEUTRAL",
            chart_score=50.0,
            confidence=0.0,
            mtf_alignment_score=50.0,
            approved=True,
            reasons=[reason],
            warnings=[reason],
            metadata={
                "chart_context_status": "SKIPPED_LOW_SCAN_BUDGET",
                "non_blocking_budget_guard": metadata or {},
            },
        )

    def _neutral_professional_context(self, instrument: str, market: Any, reason: str, metadata: dict[str, Any] | None = None) -> ProfessionalContextSnapshot:
        guard = metadata or {}
        global_ctx = GlobalContextSnapshot(
            global_bias="NEUTRAL",
            global_risk_score=50.0,
            trade_permission="ALLOW",
            signals={},
            reasons=[reason],
        )
        institutional_ctx = InstitutionalActivitySnapshot(
            bias="NEUTRAL",
            score=50.0,
            futures_bias="NEUTRAL",
            options_bias="NEUTRAL",
            squeeze_risk="UNKNOWN",
            reasons=[reason],
            metadata={"non_blocking_budget_guard": guard},
        )
        order_flow_ctx = OrderFlowSnapshot(
            score=50.0,
            bias="NEUTRAL",
            depth_score=50.0,
            aggressive_buy_score=50.0,
            aggressive_sell_score=50.0,
            delta_score=50.0,
            absorption_side="NONE",
            sweep_direction="NONE",
            reasons=[reason],
            metadata={"non_blocking_budget_guard": guard},
        )
        profile_ctx = MarketProfileSnapshot(
            profile_state="UNKNOWN",
            score=50.0,
            reasons=[reason],
            metadata={"non_blocking_budget_guard": guard},
        )
        buyer_seller_ctx = BuyerSellerSnapshot(
            buyer_score=50.0,
            seller_score=50.0,
            favored_side="BALANCED",
            iv_expansion_probability=0.0,
            iv_crush_probability=0.0,
            theta_edge_score=50.0,
            gamma_edge_score=50.0,
            reasons=[reason],
            metadata={"non_blocking_budget_guard": guard},
        )
        bias_ctx = MarketBiasSnapshot(
            opening_bias="NEUTRAL",
            confidence=50.0,
            allow_directional=True,
            allow_short_vol=True,
            reasons=[reason],
            metadata={"non_blocking_budget_guard": guard},
        )
        daily_plan = DailyTradePlan(
            primary_bias="NEUTRAL",
            preferred_strategy_families=["DIRECTIONAL_SPREADS", "VOLATILITY_BUYING", "VOLATILITY_SELLING"],
            blocked_strategy_families=[],
            max_risk_multiplier=1.0,
            watch_levels=[],
            checklist=["Validate core quote truth", "Validate executable spread truth", "Respect risk gates"],
            metadata={"non_blocking_budget_guard": guard},
        )
        report = PreMarketReport(
            timestamp=datetime.now(),
            summary="Professional context skipped by non-blocking scan budget guard.",
            bias="NEUTRAL",
            preferred_strategy_families=daily_plan.preferred_strategy_families,
            blocked_strategy_families=daily_plan.blocked_strategy_families,
            risk_multiplier=daily_plan.max_risk_multiplier,
            checklist=daily_plan.checklist,
            metadata={"non_blocking_budget_guard": guard},
        )
        return ProfessionalContextSnapshot(
            timestamp=datetime.now(),
            global_context=global_ctx,
            institutional_activity=institutional_ctx,
            order_flow=order_flow_ctx,
            market_profile=profile_ctx,
            buyer_seller=buyer_seller_ctx,
            market_bias=bias_ctx,
            daily_plan=daily_plan,
            pre_market_report=report,
            composite_score=50.0,
            permission="ALLOW",
            reasons=[reason],
            metadata={
                "instrument": instrument,
                "spot": float(getattr(market, "spot_price", 0.0) or 0.0),
                "missing_context": [],
                "context_confidence": 0.0,
                "skipped": True,
                "skip_reason": "LOW_SCAN_BUDGET",
                "non_blocking_budget_guard": guard,
            },
        )

    def _neutral_market_prediction_report(self, instrument: str, reason: str, metadata: dict[str, Any] | None = None) -> MarketPredictionReport:
        return MarketPredictionReport(
            schema_version=SCHEMA_VERSION,
            prediction_id=f"PRED-SKIP-{uuid4().hex[:8]}",
            timestamp=datetime.now().isoformat(),
            instrument=instrument,
            primary_timeframe="5m",
            next_candle_bias="NEUTRAL",
            next_candle_confidence=0.0,
            next_candle_type="UNKNOWN",
            expected_range_low=None,
            expected_range_high=None,
            market_move_bias="NEUTRAL",
            market_move_confidence=0.0,
            market_regime="UNKNOWN",
            trend_strength="UNKNOWN",
            breakout_probability=0.0,
            fakeout_risk="UNKNOWN",
            reversal_risk="UNKNOWN",
            continuation_probability=0.0,
            range_bound_probability=0.0,
            volatility_expansion_probability=0.0,
            premium_decay_risk="UNKNOWN",
            premium_momentum_side="NEUTRAL",
            entry_quality_grade="C",
            entry_quality_score=50.0,
            exit_risk="UNKNOWN",
            stoploss_safety="UNKNOWN",
            trade_failure_risk="UNKNOWN",
            no_trade_risk="UNKNOWN",
            trade_permission_impact="NEUTRAL",
            invalidation_level=None,
            confirmation_level=None,
            expected_behavior="Advisory prediction skipped to protect scan deadline.",
            plain_summary="Market prediction skipped by non-blocking scan budget guard.",
            simple_action="FOLLOW_CORE_EXECUTION_GATES",
            key_reasons=[reason],
            warnings=[reason],
            metadata={"non_blocking_budget_guard": metadata or {}, "skipped": True},
        )

    def _make_superseded_decision(
        self,
        *,
        instrument: str,
        decision_id: str,
        market_snapshot_id: str,
        chain_snapshot_id: str,
        request_token: DecisionRequestToken,
        mode: TradingMode,
    ) -> StrategyDecision:
        status = self.decision_request_coalescer.status(request_token)
        primary = "SUPERSEDED_DECISION_REQUEST_DIAGNOSTIC_ONLY"
        regime = RegimeSnapshot(
            timestamp=datetime.now(),
            primary_regime=MarketRegime.NO_TRADE,
            confidence=0.0,
            trend_score=0.0,
            range_score=0.0,
            volatility_score=0.0,
            chop_score=100.0,
            reasons=[primary],
            time_segment="REQUEST_SUPERSEDED",
        )
        chart = ChartIntelligenceSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            final_direction="NO_TRADE",
            chart_score=0.0,
            confidence=0.0,
            key_levels=[],
            triggers=[],
            risk_flags=[primary],
            metadata={
                "decision_request_status": status.to_dict(),
                "trade_eligible": False,
                "analysis_available": True,
            },
        )
        return StrategyDecision(
            datetime.now(),
            DecisionStatus.NO_TRADE,
            instrument,
            None,
            0.0,
            regime,
            [],
            None,
            None,
            None,
            [primary],
            decision_id=decision_id,
            market_snapshot_id=market_snapshot_id,
            option_chain_snapshot_id=chain_snapshot_id,
            data_source="DECISION_REQUEST_COALESCER",
            risk_snapshot=PortfolioRiskSnapshot.blocked(primary),
            chart_snapshot=chart,
            professional_context=None,
            primary_reject_reason=primary,
            secondary_reject_reasons=[],
            rejection_stage="DECISION_REQUEST_COALESCER",
            rejection_severity="BLOCK",
            final_action="NO_TRADE",
            human_explanation=(
                "A newer same-symbol decision request superseded this in-flight request. "
                "This result is diagnostic-only and cannot become PAPER/LIVE executable."
            ),
            mtf_candles={},
            decision_intelligence={
                "decision_request_status": status.to_dict(),
                "decision_request_coalescer_metrics": self.decision_request_coalescer.metrics(),
                "diagnostic_only_superseded": True,
                "trade_eligible": False,
                "analysis_available": True,
                "paper_live_common_path": True,
                "current_decision_waits_for_repair": False,
                "mode": mode.value if hasattr(mode, "value") else str(mode),
            },
        )

    def _make_no_prepared_state_decision(
        self,
        *,
        instrument: str,
        decision_id: str,
        market_snapshot_id: str,
        chain_snapshot_id: str,
        envelope: DecisionSnapshotEnvelope,
        mode: Any,
    ) -> StrategyDecision:
        reason_codes = list(envelope.reason_codes or []) or ["NO_PREPARED_VERSIONED_STATE"]
        if envelope.diagnostic_only_late:
            reason = "DIAGNOSTIC_ONLY_LATE: snapshot-read deadline expired before trade eligibility could be established"
        elif not envelope.trade_eligible:
            reason = "DIAGNOSTIC_ONLY_SNAPSHOT_READ_NOT_TRADE_ELIGIBLE: SnapshotReadService blocked current decision before data-quality, strategy, risk, or order stages"
        else:
            reason = "DIAGNOSTIC_ONLY_SNAPSHOT_READ_NOT_TRADE_ELIGIBLE: SnapshotReadService did not produce an executable current-decision envelope"
        primary = f"{reason}; reason_codes={','.join(reason_codes[:6])}"
        regime = RegimeSnapshot(
            timestamp=datetime.now(),
            primary_regime=MarketRegime.NO_TRADE,
            confidence=0.0,
            trend_score=0.0,
            range_score=0.0,
            volatility_score=0.0,
            chop_score=100.0,
            reasons=[primary],
            time_segment="SNAPSHOT_READ_SERVICE_FINAL_INPUT",
        )
        chart = ChartIntelligenceSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            final_direction="NEUTRAL",
            chart_score=0.0,
            confidence=0.0,
            approved=False,
            reasons=["Chart intelligence skipped because SnapshotReadService blocked current decision before downstream analysis."],
            metadata={
                "skipped": True,
                "skip_reason": "SNAPSHOT_READ_SERVICE_NOT_TRADE_ELIGIBLE",
                "decision_snapshot_envelope": envelope.to_dict(),
            },
        )
        return StrategyDecision(
            datetime.now(),
            DecisionStatus.NO_TRADE,
            instrument,
            None,
            0.0,
            regime,
            [],
            None,
            None,
            None,
            [primary],
            decision_id=decision_id,
            market_snapshot_id=market_snapshot_id,
            option_chain_snapshot_id=chain_snapshot_id,
            data_source="SNAPSHOT_READ_SERVICE",
            risk_snapshot=PortfolioRiskSnapshot.blocked("SNAPSHOT_READ_NOT_TRADE_ELIGIBLE"),
            chart_snapshot=chart,
            professional_context=None,
            primary_reject_reason=primary,
            secondary_reject_reasons=reason_codes[1:],
            rejection_stage="SNAPSHOT_READ_SERVICE_FINAL_INPUT",
            rejection_severity="BLOCK",
            final_action="NO_TRADE",
            human_explanation=(
                "SnapshotReadService did not produce a trade-eligible immutable decision envelope. "
                "The current decision is diagnostic-only and cannot become PAPER/LIVE executable."
            ),
            mtf_candles={},
            decision_intelligence={
                "diagnostic_only_snapshot_read_not_trade_eligible": True,
                "trade_eligible": False,
                "analysis_available": True,
                "paper_live_common_path": True,
                "decision_snapshot_envelope": envelope.to_dict(),
                "versioned_state_store_metrics": self.versioned_state_store.metrics(),
                "snapshot_read_service_final_input": True,
                "hot_path_read_contract": "SNAPSHOT_READ_SERVICE_FINAL_INPUT",
                "forbidden_hot_path_provider_fetch": False,
                "current_decision_waits_for_prepare": False,
                "mode": mode.value if hasattr(mode, "value") else str(mode),
            },
        )

    def _make_no_prepared_chain_decision(
        self,
        *,
        instrument: str,
        decision_id: str,
        market_snapshot_id: str,
        chain_snapshot_id: str,
        bundle: Any,
        market: Any,
        envelope: DecisionSnapshotEnvelope,
        mode: TradingMode,
    ) -> StrategyDecision:
        primary = "DIAGNOSTIC_ONLY_NO_PREPARED_OPTION_CHAIN_SNAPSHOT"
        regime = RegimeSnapshot(
            timestamp=datetime.now(),
            primary_regime=MarketRegime.NO_TRADE,
            confidence=0.0,
            trend_score=0.0,
            range_score=0.0,
            volatility_score=0.0,
            chop_score=100.0,
            reasons=[primary],
            time_segment="PREPARED_CHAIN_MISSING",
        )
        chain = OptionChainSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            expiry=getattr(bundle, "expiry", "") or "NO_PREPARED_CHAIN",
            spot_price=float(getattr(market, "spot_price", 0.0) or 0.0),
            strikes=[],
            metadata={
                "diagnostic_only": True,
                "reason": primary,
                "decision_snapshot_envelope": envelope.to_dict(),
            },
        )
        chart = ChartIntelligenceSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            final_direction="NO_TRADE",
            chart_score=0.0,
            confidence=0.0,
            key_levels=[],
            triggers=[],
            risk_flags=[primary],
            metadata={
                "skip_reason": primary,
                "hot_path_option_chain_rebuild_allowed": False,
            },
        )
        return StrategyDecision(
            datetime.now(),
            DecisionStatus.NO_TRADE,
            instrument,
            None,
            0.0,
            regime,
            [],
            None,
            None,
            None,
            [primary],
            decision_id=decision_id,
            market_snapshot_id=market_snapshot_id,
            option_chain_snapshot_id=chain_snapshot_id,
            data_source=getattr(bundle, "source", "VERSIONED_STATE_STORE"),
            risk_snapshot=PortfolioRiskSnapshot.blocked(primary),
            chart_snapshot=chart,
            professional_context=None,
            primary_reject_reason=primary,
            secondary_reject_reasons=[],
            rejection_stage="SNAPSHOT_READ_SERVICE_FINAL_INPUT",
            rejection_severity="BLOCK",
            final_action="NO_TRADE",
            human_explanation=(
                "Prepared option-chain snapshot was missing from versioned state. "
                "The decision hot path did not rebuild the chain and returned diagnostic-only NO_TRADE."
            ),
            mtf_candles=getattr(bundle, "mtf", {}) or {},
            decision_intelligence={
                "diagnostic_only_no_prepared_option_chain_snapshot": True,
                "trade_eligible": False,
                "analysis_available": True,
                "paper_live_common_path": True,
                "decision_snapshot_envelope": envelope.to_dict(),
                "versioned_state_store_metrics": self.versioned_state_store.metrics(),
                "hot_path_option_chain_rebuild_allowed": False,
                "chain_diagnostic": chain.metadata,
                "mode": mode.value if hasattr(mode, "value") else str(mode),
            },
        )

    def _make_data_unsafe_decision(
        self,
        *,
        instrument: str,
        decision_id: str,
        market_snapshot_id: str,
        chain_snapshot_id: str,
        bundle: Any,
        market: Any,
        data_reasons: list[str],
        mode: Any,
    ) -> StrategyDecision:
        """Return immediate NO_TRADE when live market-data truth is unsafe.

        This keeps Unified Truth strict without wasting minutes in downstream
        chart/Greeks/prediction layers on a snapshot that can never be traded.
        """
        chain = OptionChainSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            expiry=bundle.expiry or "NO_LIVE_EXPIRY",
            spot_price=float(getattr(market, "spot_price", 0.0) or 0.0),
            strikes=[],
            metadata={
                "fast_fail": True,
                "source": getattr(bundle, "source", "UNKNOWN"),
                "data_reasons": list(data_reasons or []),
            },
        )
        truth = self.decision_truth_guard.evaluate_pre_strategy(
            bundle=bundle,
            market=market,
            chain=chain,
            data_ok=False,
            data_reasons=data_reasons,
            volatility_report=None,
            prediction={},
            mode=mode.value if hasattr(mode, "value") else str(mode),
        )
        regime = RegimeSnapshot(
            timestamp=datetime.now(),
            primary_regime=MarketRegime.NO_TRADE,
            confidence=0.0,
            trend_score=0.0,
            range_score=0.0,
            volatility_score=0.0,
            chop_score=100.0,
            reasons=[truth.primary_reason],
            time_segment="DATA_UNSAFE_FAST_FAIL",
        )
        chart = ChartIntelligenceSnapshot(
            timestamp=datetime.now(),
            instrument=instrument,
            final_direction="NEUTRAL",
            chart_score=0.0,
            confidence=0.0,
            approved=False,
            reasons=["Chart intelligence skipped because live data truth failed."],
            metadata={
                "skipped": True,
                "skip_reason": truth.primary_reason,
                "decision_truth_guard_pre_strategy": truth.to_dict(),
            },
        )
        market.metadata["decision_truth_guard_pre_strategy"] = truth.to_dict()
        return StrategyDecision(
            datetime.now(),
            DecisionStatus.NO_TRADE,
            instrument,
            None,
            0.0,
            regime,
            [],
            None,
            None,
            None,
            truth.to_reasons(),
            decision_id=decision_id,
            market_snapshot_id=market_snapshot_id,
            option_chain_snapshot_id=chain_snapshot_id,
            data_source=getattr(bundle, "source", "UNKNOWN"),
            risk_snapshot=PortfolioRiskSnapshot(),
            chart_snapshot=chart,
            professional_context=None,
            primary_reject_reason=truth.primary_reason,
            secondary_reject_reasons=truth.reasons[1:],
            rejection_stage=truth.stage,
            rejection_severity=truth.severity,
            final_action="NO_TRADE",
            human_explanation="Decision Truth Guard blocked the cycle before heavy analysis: " + truth.primary_reason,
            mtf_candles=getattr(bundle, "mtf", {}) or {},
            decision_intelligence={
                "decision_truth_guard": truth.to_dict(),
                "fast_fail_data_unsafe": True,
                "snapshot_stage_timings_ms": dict((getattr(bundle, "data_quality", None).stage_timings_ms if getattr(bundle, "data_quality", None) is not None else {}) or {}),
                "data_quality_diagnostics": dict((getattr(bundle, "data_quality", None).diagnostics if getattr(bundle, "data_quality", None) is not None else {}) or {}),
                "skipped_heavy_layers": [
                    "option_chain_analysis",
                    "greeks_surface",
                    "volatility_intelligence",
                    "chart_intelligence",
                    "professional_context",
                    "market_prediction",
                    "strategy_scoring",
                ],
            },
        )

    def _phase5_hot_path_purity_guard_diagnostics(self, envelope: DecisionSnapshotEnvelope) -> list[dict[str, Any]]:
        """Apply the Phase-5 HotPathPurityGuard to live snapshot-read metrics.

        Senior-review fix: the guard must be part of the current-decision
        runtime, not only a standalone class tested in isolation.  SnapshotRead
        already marks forbidden metric evidence as non-trade-eligible; this
        method additionally runs the guard and exposes role-friendly diagnostics
        for QA/support/reports without waiting for repair or doing any I/O.
        """
        guard = HotPathPurityGuard(raise_on_violation=False)
        metric_to_operation = {
            "scan_time_kite_quote_calls": "BROKER_REST_QUOTE_FETCH",
            "scan_time_historical_calls": "HISTORICAL_CANDLE_FETCH",
            "scan_time_full_option_chain_rebuilds": "FULL_OPTION_CHAIN_REBUILD",
            "scan_time_live_snapshot_provider_calls": "BROKER_REST_QUOTE_FETCH",
            "scan_time_dashboard_write_calls": "DASHBOARD_WRITE",
            "scan_time_repair_wait_ms": "EXTERNAL_WEB_FETCH",
            "decision_hot_path_file_writes": "HEAVY_FILESYSTEM_IO",
            "decision_hot_path_dashboard_writes": "DASHBOARD_WRITE",
        }
        metrics = dict(getattr(envelope, "runtime_proof_metrics", {}) or {})
        for metric, operation in metric_to_operation.items():
            try:
                value = float(metrics.get(metric, 0) or 0)
            except Exception:
                value = 0.0
            if value > 0:
                guard.check_operation(operation, stage="decision_hot_path", detail=f"{metric}={value}")
        return guard.diagnostics()

    def _phase5_expired_snapshot_envelope(
        self,
        envelope: DecisionSnapshotEnvelope,
        *,
        reason: str = "DECISION_SNAPSHOT_TTL_EXPIRED_BEFORE_DATA_QUALITY",
    ) -> DecisionSnapshotEnvelope:
        """Return a diagnostic-only envelope when the immutable snapshot TTL expires.

        Phase 5 requires valid_until to be enforced before downstream data-quality,
        strategy, risk, or order stages.  This prevents a snapshot that was valid
        at read time from becoming executable after compatibility adaptation or
        any other non-authoritative work consumes the TTL.
        """
        reasons = tuple(dict.fromkeys((*tuple(envelope.reason_codes or ()), reason)))
        return DecisionSnapshotEnvelope(
            snapshot_id=envelope.snapshot_id,
            decision_id=envelope.decision_id,
            symbol=envelope.symbol,
            cycle_id=envelope.cycle_id,
            created_at=envelope.created_at,
            created_at_monotonic=envelope.created_at_monotonic,
            valid_until_monotonic=envelope.valid_until_monotonic,
            created_at_wall=envelope.created_at_wall,
            created_at_mono_ns=envelope.created_at_mono_ns,
            valid_until_mono_ns=envelope.valid_until_mono_ns,
            state_versions=dict(envelope.state_versions),
            freshness_ages_ms=dict(envelope.freshness_ages_ms),
            selected_leg_executable_status=dict(envelope.selected_leg_executable_status),
            spread_slippage_readiness=dict(envelope.spread_slippage_readiness),
            mtf_readiness=dict(envelope.mtf_readiness),
            risk_readiness=dict(envelope.risk_readiness),
            broker_truth_readiness=dict(envelope.broker_truth_readiness),
            idempotency_readiness=dict(envelope.idempotency_readiness),
            readiness_state="DIAGNOSTIC_ONLY_LATE",
            missing_layers=tuple(envelope.missing_layers),
            degraded_layers=tuple(envelope.degraded_layers),
            hard_block_layers=tuple(dict.fromkeys((*tuple(envelope.hard_block_layers or ()), "deadline"))),
            reason_codes=reasons,
            policy_config_model_versions=dict(envelope.policy_config_model_versions),
            snapshot_read_latency_ms=envelope.snapshot_read_latency_ms,
            consistency_check_latency_ms=envelope.consistency_check_latency_ms,
            snapshot_consistency_status=envelope.snapshot_consistency_status,
            layer_consistency_diagnostics=dict(envelope.layer_consistency_diagnostics),
            trade_eligible_data_truth=False,
            trade_eligible=False,
            analysis_available=True,
            diagnostic_only_late=True,
            data_source_summary={**dict(envelope.data_source_summary), "snapshot_ttl_enforced_before_downstream": True},
            hot_path_purity=dict(envelope.hot_path_purity),
            runtime_proof_metrics=dict(envelope.runtime_proof_metrics),
        )


    def run_once(self, instrument: str | None = None, stage_event_sink: Any | None = None, deadline_context: Any | None = None) -> StrategyDecision:
        decision_id = f"DEC-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}"
        instrument = instrument or self.settings.get("instruments.default", "BANKNIFTY")
        mode = TradingMode(self.settings.get("app.mode", "PAPER"))
        request_token = self.decision_request_coalescer.claim(
            instrument,
            cycle_id=str(getattr(self, "current_scan_cycle_id", "") or ""),
        )
        self._decision_request_tokens_by_decision_id[decision_id] = request_token
        market_snapshot_id = f"MS-{decision_id}"
        chain_snapshot_id = f"OC-{decision_id}"
        profiler = DecisionLatencyProfiler(
            decision_id=decision_id,
            symbol=instrument,
            mode=mode.value if hasattr(mode, "value") else str(mode),
            warn_ms=float(self.settings.get("decision_latency.warn_ms", self.settings.get("performance.decision_pipeline_target_ms", 2000.0)) or 2000.0),
            breach_ms=float(self.settings.get("decision_latency.breach_ms", self.settings.get("performance.symbol_scan_hard_timeout_ms", 8000.0)) or 8000.0),
            event_sink=stage_event_sink if stage_event_sink is not None else self.stage_event_sink,
            console_trace_enabled=bool(self.settings.get("performance.console_stage_trace_enabled", True)),
            console_trace_level=str(self.settings.get("performance.console_stage_trace_level", "BASIC") or "BASIC"),
            stage_warn_threshold_ms=float(self.settings.get("performance.stage_warn_threshold_ms", 750.0) or 750.0),
            cycle=getattr(self, "current_scan_cycle_id", None),
        )
        function_profiler = HotPathFunctionProfiler(
            symbol=instrument,
            decision_id=decision_id,
            cycle=getattr(self, "current_scan_cycle_id", None),
            enabled=bool(self.settings.get("performance.function_level_profiler_enabled", True)),
            slow_call_threshold_ms=float(self.settings.get("performance.function_profiler_slow_call_ms", 250.0) or 250.0),
        )
        profiler._event("DECISION_PIPELINE_STARTED", "DECISION_PIPELINE_RUN_ONCE", timeout_budget_ms=float(self.settings.get("runtime.max_symbol_scan_seconds", 8) or 8) * 1000.0)
        if deadline_context is not None:
            deadline_context.check("DECISION_PIPELINE_STARTED")

        # Phase-5 strict final-input contract: SnapshotReadService is the first
        # authoritative current-decision read.  The older VersionedDecisionStateStore
        # may still exist for replay/audit/compatibility, but it must not gate the
        # live decision path or be treated as the final input source.
        prepared_state = None
        bundle = None
        profiler.mark("versioned_state_read_hit", 0.0)

        request_status = self.decision_request_coalescer.status(request_token)
        if not request_status.current:
            decision = self._make_superseded_decision(
                instrument=instrument,
                decision_id=decision_id,
                market_snapshot_id=market_snapshot_id,
                chain_snapshot_id=chain_snapshot_id,
                request_token=request_token,
                mode=mode,
            )
            return attach_truth(self._attach_strategy_decision_truth(decision, mode=mode, chain=None, profiler=profiler, function_profiler=function_profiler))

        profiler.mark("snapshot_fetch", 0.0)
        profiler.mark("versioned_state_publish", 0.0)
        with profiler.stage("snapshot_read"):
            if deadline_context is not None:
                deadline_context.check("snapshot_read")
            with function_profiler.call("snapshot_read", "SnapshotReadService.read", module="optionedge_ai.state_store.decision_snapshot", category="state/read"):
                decision_snapshot_envelope = self.snapshot_read_service.read(
                    symbol=instrument,
                    cycle_id=str(getattr(self, "current_scan_cycle_id", "") or ""),
                    decision_id=decision_id,
                    deadline_context=deadline_context,
                )
            self._last_decision_snapshot_envelope = decision_snapshot_envelope
            phase5_hot_path_guard_violations = self._phase5_hot_path_purity_guard_diagnostics(decision_snapshot_envelope)
            if phase5_hot_path_guard_violations:
                profiler.mark("phase5_hot_path_purity_violations", float(len(phase5_hot_path_guard_violations)))
            profiler.mark("snapshot_read_ms", decision_snapshot_envelope.snapshot_read_latency_ms)
            profiler.mark("snapshot_consistency_check_ms", decision_snapshot_envelope.consistency_check_latency_ms)
            if decision_snapshot_envelope.diagnostic_only_late or not decision_snapshot_envelope.trade_eligible:
                # Phase-5 fail-fast contract: SnapshotReadService is the final
                # current-decision input authority.  If it marks the snapshot
                # late, missing, stale, unsafe, or otherwise not trade-eligible,
                # do not run data-quality, strategy, risk, or order stages.
                # Repairs may be scheduled only for future state and the current
                # decision never waits for them.
                self._last_api_repair_submit_results = [] if decision_snapshot_envelope.diagnostic_only_late else self._schedule_snapshot_repairs(decision_snapshot_envelope, bundle=None)
                decision = self._make_no_prepared_state_decision(
                    instrument=instrument,
                    decision_id=decision_id,
                    market_snapshot_id=market_snapshot_id,
                    chain_snapshot_id=chain_snapshot_id,
                    envelope=decision_snapshot_envelope,
                    mode=mode,
                )
                if phase5_hot_path_guard_violations:
                    decision.decision_intelligence = dict(decision.decision_intelligence or {})
                    decision.decision_intelligence["phase5_hot_path_purity_guard_violations"] = phase5_hot_path_guard_violations
                return attach_truth(self._attach_strategy_decision_truth(decision, mode=mode, chain=None, profiler=profiler, function_profiler=function_profiler))
            repair_results = self._schedule_snapshot_repairs(decision_snapshot_envelope, bundle=None)
            self._last_api_repair_submit_results = repair_results

        with profiler.stage("snapshot_compatibility_state_read"):
            # Build the legacy LiveSnapshotBundle/chain objects strictly from the
            # same dedicated memory stores after SnapshotReadService has approved
            # the snapshot.  This is a downstream compatibility adapter only; it
            # does not call REST, historical_data, LiveSnapshotProvider, dashboard
            # writers, or repair workers, and the decision was already authorized
            # by SnapshotReadService.
            if deadline_context is not None:
                deadline_context.check("snapshot_compatibility_state_read")
            prepared_state, bundle, snapshot_adapter_diagnostics = self._prepared_decision_state_from_quote_state_store(
                instrument=instrument,
                decision_id=decision_id,
                mode=mode,
                cycle_id=str(getattr(self, "current_scan_cycle_id", "") or ""),
                deadline_context=deadline_context,
            )
            if isinstance(prepared_state, dict):
                prepared_state.setdefault("data_source_summary", {})["current_decision_input_authority"] = "SnapshotReadService.read"
                prepared_state["data_source_summary"]["versioned_state_store_used_as_decision_input"] = False
                prepared_state.setdefault("runtime_proof_metrics", {})["scan_time_live_snapshot_provider_calls"] = 0
                prepared_state["runtime_proof_metrics"]["scan_time_repair_wait_ms"] = 0
            profiler.mark("snapshot_compatibility_state_read_ms", float((snapshot_adapter_diagnostics or {}).get("elapsed_ms", 0.0) or 0.0))
            if time.monotonic() > float(decision_snapshot_envelope.valid_until_monotonic or 0.0):
                decision_snapshot_envelope = self._phase5_expired_snapshot_envelope(decision_snapshot_envelope)
                self._last_decision_snapshot_envelope = decision_snapshot_envelope
                decision = self._make_no_prepared_state_decision(
                    instrument=instrument,
                    decision_id=decision_id,
                    market_snapshot_id=market_snapshot_id,
                    chain_snapshot_id=chain_snapshot_id,
                    envelope=decision_snapshot_envelope,
                    mode=mode,
                )
                return attach_truth(self._attach_strategy_decision_truth(decision, mode=mode, chain=None, profiler=profiler, function_profiler=function_profiler))
        profiler.from_existing(dict((getattr(bundle, "data_quality", None).stage_timings_ms if getattr(bundle, "data_quality", None) is not None else {}) or {}), prefix="snapshot_provider.")
        with profiler.stage("data_quality"):
            if deadline_context is not None:
                deadline_context.check("data_quality")
            data_ok, data_reasons = self.data_quality.assert_approved(bundle)
        market = bundle.market

        # Fast fail: if broker/live-feed truth is unsafe, do NOT run chart intelligence,
        # option-chain analysis, Greeks, prediction, professional context or Telegram-worthy
        # pattern scans. Trading-time seconds are precious; unsafe feed must produce an
        # immediate NO_TRADE result and move to the next symbol. The heavy layers are
        # useful only after the live data truth foundation is available.
        if not data_ok:
            decision = self._make_data_unsafe_decision(
                instrument=instrument,
                decision_id=decision_id,
                market_snapshot_id=market_snapshot_id,
                chain_snapshot_id=chain_snapshot_id,
                bundle=bundle,
                market=market,
                data_reasons=data_reasons,
                mode=mode,
            )
            return attach_truth(self._attach_strategy_decision_truth(decision, mode=mode, chain=None, profiler=profiler, function_profiler=function_profiler))

        with profiler.stage("option_chain_read"):
            if deadline_context is not None:
                deadline_context.check("option_chain_read")
            chain = (prepared_state or {}).get("_prepared_option_chain_snapshot") if isinstance(prepared_state, dict) else None
            if chain is None:
                decision = self._make_no_prepared_chain_decision(
                    instrument=instrument,
                    decision_id=decision_id,
                    market_snapshot_id=market_snapshot_id,
                    chain_snapshot_id=chain_snapshot_id,
                    bundle=bundle,
                    market=market,
                    envelope=decision_snapshot_envelope,
                    mode=mode,
                )
                return attach_truth(self._attach_strategy_decision_truth(decision, mode=mode, chain=None, profiler=profiler, function_profiler=function_profiler))
            profiler.mark("option_chain_read_ms", 0.0)
        expiry_candidates = list((getattr(market, "metadata", {}) or {}).get("available_expiries") or [])
        if not expiry_candidates:
            expiry_candidates = [chain.expiry]
        expiry_universe_truth = build_expiry_universe_truth(
            instrument,
            chain.expiry,
            expiry_candidates,
            elapsed_ms=float(((getattr(market, "metadata", {}) or {}).get("snapshot_stage_timings_ms") or {}).get("snapshot_provider.expiry_resolve_ms", 0.0) or 0.0),
            source=str((getattr(market, "metadata", {}) or {}).get("expiry_universe_source") or "BROKER_INSTRUMENT_MASTER"),
        )
        chain.metadata["expiry_universe_truth"] = expiry_universe_truth.to_dict()
        market.metadata["expiry_universe_truth"] = expiry_universe_truth.to_dict()
        mtf_availability_truth = build_mtf_availability_truth(
            instrument, bundle.mtf, decision_id=decision_id, degraded_rows=((getattr(market, "metadata", {}) or {}).get("mtf_degraded") or (bundle.data_quality.diagnostics or {}).get("mtf_degraded", [])),
            require_all=bool(self.settings.get("entry_timing.require_all_mtf", False)),
        )
        chain.metadata["entry_timing_truth"] = mtf_availability_truth.to_dict()
        market.metadata["entry_timing_truth"] = mtf_availability_truth.to_dict()
        greeks_skip, greeks_skip_meta = self._optional_layer_budget_skip("greeks_surface", deadline_context)
        if greeks_skip:
            profiler.skip_stage("greeks_surface", greeks_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            full_greeks = self._neutral_greeks_surface(instrument, market, greeks_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            chain.metadata["greeks_surface_budget_guard"] = greeks_skip_meta
            market.metadata["greeks_surface_budget_guard"] = greeks_skip_meta
        else:
            with profiler.stage("greeks_surface"):
                if deadline_context is not None:
                    deadline_context.check("greeks_surface")
                with function_profiler.call("greeks_surface", "InstitutionalGreeksEngine.build_full_snapshot", module="optionedge_ai.greeks.institutional_greeks_engine", category="cpu"):
                    full_greeks = self.institutional_greeks.build_full_snapshot(instrument, market.spot_price, market.future_price, {chain.expiry: chain.strikes})
        chain.metadata["greeks_surface_quality_score"] = full_greeks.quality_score
        chain.metadata["greeks_surface_snapshot"] = full_greeks
        chain.metadata["gamma_exposure_top"] = full_greeks.gamma_exposure_map[:10]
        chain.metadata["scenario_greeks"] = full_greeks.scenario_results[:9]
        event_skip, event_skip_meta = self._optional_layer_budget_skip("event_context", deadline_context)
        if event_skip:
            profiler.skip_stage("event_context", event_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            news = self._neutral_event_context(event_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            event_ms = 0.0
            event_cache_status = "SKIPPED_LOW_SCAN_BUDGET"
        else:
            with profiler.stage("event_context"):
                if deadline_context is not None:
                    deadline_context.check("event_context")
                event_started = time.perf_counter()
                with function_profiler.call("event_context", "ManualEventLoader.scan", module="optionedge_ai.news_event.manual_event_loader", category="file/cache"):
                    news = self.event_loader.scan()
                event_ms = (time.perf_counter() - event_started) * 1000.0
            event_cache_status = "PROFILED"
        event_context_truth = infer_freshness(
            context_name="event_context",
            market_date=datetime.now().date().isoformat(),
            source_version=source_version_from_path(getattr(self.event_loader, "path", getattr(self.event_loader, "calendar_path", ""))),
            build_ms=event_ms,
            cache_status=event_cache_status,
            is_intraday_live=False,
        )
        event_truth_payload = event_context_truth.to_dict()
        if event_skip:
            event_truth_payload["non_blocking_budget_guard"] = event_skip_meta
        market.metadata["event_context_truth"] = event_truth_payload
        volatility_skip, volatility_skip_meta = self._optional_layer_budget_skip("volatility", deadline_context)
        if volatility_skip:
            profiler.skip_stage("volatility", volatility_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            volatility_report = self._neutral_volatility_report(instrument, market, volatility_skip_meta.get("reason", "LOW_SCAN_BUDGET"), volatility_skip_meta)
        else:
            with profiler.stage("volatility"):
                if deadline_context is not None:
                    deadline_context.check("volatility")
                with function_profiler.call("volatility", "VolatilityIntelligenceEngine.evaluate", module="optionedge_ai.volatility", category="cpu"):
                    volatility_report = self.volatility_intelligence.evaluate(instrument=instrument, market=market, chain=chain, mtf=bundle.mtf, news=news)
        chain.metadata["volatility_intelligence"] = volatility_report.to_dict()
        market.metadata["volatility_intelligence"] = volatility_report.to_dict()
        # Keep the existing core flow compatible by adapting the richer volatility report
        # into the legacy compact VolatilitySnapshot consumed by downstream modules.
        vol = VolatilitySnapshot(
            realized_vol=volatility_report.realized_vol or self.settings.get("greeks.fallback_iv", 0.18),
            implied_vol=volatility_report.atm_iv or self.settings.get("greeks.fallback_iv", 0.18),
            iv_rank=volatility_report.iv_rank,
            iv_percentile=volatility_report.iv_percentile,
            skew_score=max(0.0, min(100.0, 50.0 + (volatility_report.put_skew - volatility_report.call_skew) * 600.0)),
            expected_move_pct=volatility_report.expected_move_pct,
            volatility_state=volatility_report.vol_regime,
        )
        chart_skip, chart_skip_meta = self._optional_layer_budget_skip("chart_intelligence", deadline_context)
        if chart_skip:
            profiler.skip_stage("chart_intelligence", chart_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            chart = self._neutral_chart_snapshot(instrument, chart_skip_meta.get("reason", "LOW_SCAN_BUDGET"), chart_skip_meta)
        else:
            with profiler.stage("chart_intelligence"):
                if deadline_context is not None:
                    deadline_context.check("chart_intelligence")
                chart_cache_key = self._stable_analysis_cache_key(instrument=instrument, expiry=chain.expiry, spot=market.spot_price, mtf=bundle.mtf)
                cached_chart = self._chart_context_cache.get(instrument)
                if cached_chart and cached_chart[0] == chart_cache_key:
                    chart = cached_chart[1]
                    chart.metadata = dict(getattr(chart, "metadata", {}) or {})
                    chart.metadata["chart_context_status"] = "CACHE_HIT"
                    chart.metadata["chart_detail_generation"] = "BACKGROUND_OR_SKIPPED"
                    profiler.mark("chart_intelligence_cache_hit", 1.0)
                    try:
                        profiler._event("CHART_INTELLIGENCE_CACHE_HIT", "chart_intelligence", cache_key=chart_cache_key)
                    except Exception:
                        pass
                else:
                    with function_profiler.call("chart_intelligence", "ChartIntelligenceEngine.analyze", module="optionedge_ai.chart_intelligence.chart_intelligence_engine", category="cpu/cache", cache_status="MISS"):
                        chart = self.chart_engine.analyze(instrument, bundle.mtf, chain, vol)
                    chart.metadata = dict(getattr(chart, "metadata", {}) or {})
                    chart.metadata["chart_context_status"] = "COMPACT_COMPLETED"
                    chart.metadata["chart_detail_generation"] = "BACKGROUND_OR_SKIPPED"
                    self._chart_context_cache[instrument] = (chart_cache_key, chart)
                    try:
                        profiler._event("CHART_INTELLIGENCE_COMPACT_COMPLETED", "chart_intelligence", cache_key=chart_cache_key)
                        profiler._event("CHART_INTELLIGENCE_DETAILED_QUEUED", "chart_intelligence", reason="DETAIL_PAYLOAD_NOT_IN_SCAN_HOT_PATH")
                    except Exception:
                        pass
        chart.metadata["volatility_intelligence"] = volatility_report.to_dict()
        chain.metadata["chart_intelligence"] = chart
        chain.metadata["chart_score"] = chart.chart_score
        chain.metadata["chart_direction"] = chart.final_direction
        professional_skip, professional_skip_meta = self._optional_layer_budget_skip("professional_context", deadline_context)
        if professional_skip:
            profiler.skip_stage("professional_context", professional_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            professional = self._neutral_professional_context(instrument, market, professional_skip_meta.get("reason", "LOW_SCAN_BUDGET"), professional_skip_meta)
            prof_build_ms = 0.0
            professional_cache_status = "SKIPPED_LOW_SCAN_BUDGET"
        else:
            with profiler.stage("professional_context"):
                if deadline_context is not None:
                    deadline_context.check("professional_context")
                with function_profiler.call("professional_context", "ProfessionalContextEngine.build", module="optionedge_ai.professional_context.professional_context_engine", category="cpu/file/cache"):
                    prof_started = time.perf_counter()
                    professional = self.professional_context.build(instrument, market, chain, vol, news, chart, bundle.mtf)
                    prof_build_ms = (time.perf_counter() - prof_started) * 1000.0
            professional_cache_status = "BUILT_OR_ENGINE_CACHE"
        professional_context_truth = infer_freshness(
            context_name="professional_context",
            market_date=datetime.now().date().isoformat(),
            source_version="runtime_inputs",
            build_ms=prof_build_ms,
            cache_status=professional_cache_status,
            is_intraday_live=False,
        )
        professional_truth_payload = professional_context_truth.to_dict()
        if professional_skip:
            professional_truth_payload["non_blocking_budget_guard"] = professional_skip_meta
        chain.metadata["professional_context_truth"] = professional_truth_payload
        market.metadata["professional_context_truth"] = professional_truth_payload
        chart.metadata["professional_context_truth"] = professional_truth_payload
        chain.metadata["professional_context"] = professional
        chain.metadata["global_context"] = professional.global_context
        chain.metadata["institutional_activity"] = professional.institutional_activity
        chain.metadata["order_flow"] = professional.order_flow
        chain.metadata["market_profile"] = professional.market_profile
        chain.metadata["buyer_seller"] = professional.buyer_seller
        chain.metadata["pre_market_report"] = professional.pre_market_report
        market.metadata["professional_context"] = professional
        prediction_skip, prediction_skip_meta = self._optional_layer_budget_skip("market_prediction", deadline_context)
        if prediction_skip:
            profiler.skip_stage("market_prediction", prediction_skip_meta.get("reason", "LOW_SCAN_BUDGET"))
            prediction_report = self._neutral_market_prediction_report(instrument, prediction_skip_meta.get("reason", "LOW_SCAN_BUDGET"), prediction_skip_meta)
        else:
            with profiler.stage("market_prediction"):
                if deadline_context is not None:
                    deadline_context.check("market_prediction")
                with function_profiler.call("market_prediction", "MarketMovePredictionEngine.predict", module="optionedge_ai.market_prediction", category="cpu"):
                    prediction_report = self.market_prediction_engine.predict(MarketPredictionInput(
                        instrument=instrument,
                        timestamp=datetime.now(),
                        mtf_candles=bundle.mtf,
                        market=market,
                        chain=chain,
                        volatility=vol,
                        chart=chart,
                        professional_context=professional,
                    ))
        prediction_dict = prediction_report.to_dict()
        chain.metadata["market_prediction"] = prediction_dict
        market.metadata["market_prediction"] = prediction_dict
        chart.metadata["market_prediction"] = prediction_dict
        chart.metadata["prediction_trade_permission_impact"] = prediction_report.trade_permission_impact
        chart.metadata["prediction_entry_quality_grade"] = prediction_report.entry_quality_grade
        chart.metadata["prediction_no_trade_risk"] = prediction_report.no_trade_risk
        with profiler.stage("regime_classifier"):
            if deadline_context is not None:
                deadline_context.check("regime_classifier")
            with function_profiler.call("regime_classifier", "RegimeClassifier.classify", module="optionedge_ai.regime.regime_classifier", category="cpu"):
                regime = self.regime_classifier.classify(market, chain, vol, news)
        market_time_truth = normalize_market_time_segment(getattr(regime, "time_segment", "UNKNOWN"), market_session=(getattr(market, "metadata", {}) or {}).get("market_session", ""), current_time=datetime.now())
        try:
            regime.reasons.append(f"market_time_taxonomy:{market_time_truth.normalized_time_segment}")
            if market_time_truth.normalized_time_segment != market_time_truth.original_time_segment:
                regime.time_segment = market_time_truth.normalized_time_segment
        except Exception:
            pass
        chain.metadata["market_time_taxonomy"] = market_time_truth.to_dict()
        market.metadata["market_time_taxonomy"] = market_time_truth.to_dict()
        with profiler.stage("preflight"):
            if deadline_context is not None:
                deadline_context.check("preflight")
            preflight_key = self._stable_analysis_cache_key(instrument=instrument, expiry=chain.expiry, spot=market.spot_price, mtf=bundle.mtf, regime=regime)
            cached_preflight = self._preflight_snapshot_cache.get(instrument)
            if cached_preflight and cached_preflight[0] == preflight_key:
                preflight_intelligence = cached_preflight[1]
                profiler.mark("preflight_cache_hit", 1.0)
                try:
                    profiler._event("PREFLIGHT_SNAPSHOT_CACHE_USED", "preflight", cache_key=preflight_key)
                except Exception:
                    pass
            else:
                with function_profiler.call("preflight", "TradeDecisionIntelligenceLayer.preflight", module="optionedge_ai.intelligence", category="cpu/cache", cache_status="MISS"):
                    preflight_intelligence = self.trade_intelligence.preflight(
                        instrument=instrument, market=market, mtf_candles=bundle.mtf, regime=regime, chain=chain,
                        volatility=vol, chart=chart, prediction=prediction_dict, professional_context=professional,
                    )
                self._preflight_snapshot_cache[instrument] = (preflight_key, preflight_intelligence)
                try:
                    profiler._event("PREFLIGHT_SNAPSHOT_CREATED", "preflight", cache_key=preflight_key)
                except Exception:
                    pass
        chain.metadata["trade_decision_preflight"] = preflight_intelligence.to_dict()
        market.metadata["trade_decision_preflight"] = preflight_intelligence.to_dict()
        chart.metadata["trade_decision_preflight"] = preflight_intelligence.to_dict()

        with profiler.stage("pre_strategy_truth"):
            pre_strategy_truth = self.decision_truth_guard.evaluate_pre_strategy(
                bundle=bundle, market=market, chain=chain, data_ok=data_ok, data_reasons=data_reasons,
                volatility_report=volatility_report, prediction=prediction_dict,
                mode=mode.value if hasattr(mode, "value") else str(mode),
            )
        chain.metadata["decision_truth_guard_pre_strategy"] = pre_strategy_truth.to_dict()
        market.metadata["decision_truth_guard_pre_strategy"] = pre_strategy_truth.to_dict()
        chart.metadata["decision_truth_guard_pre_strategy"] = pre_strategy_truth.to_dict()

        # Phase 9: AI/ML layer is sandbox-first. It observes the same PAPER/LIVE
        # pipeline inputs and records probabilities for research/dashboard only.
        # It cannot approve orders, bypass risk, promote strategies or override governance.
        ai_shadow_report = None
        if bool(self.settings.get("ai_shadow.enabled", True)) and not bool(self.settings.get("performance.market_fast_mode_skip_ai_shadow", True)):
            with profiler.stage("ai_shadow_pre_strategy"):
                try:
                    ai_shadow_report = self.ai_shadow_engine.evaluate_pipeline(
                        instrument=instrument, mode=mode.value if hasattr(mode, "value") else str(mode),
                        market=market, chain=chain, volatility_report=volatility_report, regime=regime, chart=chart,
                        prediction=prediction_dict, strategy="", rr=None, candidate=None, strategy_score=preflight_intelligence.trade_quality_score,
                    )
                except Exception as exc:
                    ai_shadow_report = None
                    chain.metadata["ai_shadow_error"] = repr(exc)
        else:
            profiler.skip_stage("ai_shadow_pre_strategy", "MARKET_FAST_MODE_SKIP")
        if ai_shadow_report is not None:
            chain.metadata["ai_shadow"] = ai_shadow_report.to_dict()
            market.metadata["ai_shadow"] = ai_shadow_report.to_dict()
            chart.metadata["ai_shadow"] = ai_shadow_report.to_dict()
        decision_basis_truth = build_decision_basis_truth(ai_shadow_used=ai_shadow_report is not None, deep_matrix_used=False)
        chain.metadata["decision_basis_truth"] = decision_basis_truth.to_dict()
        market.metadata["decision_basis_truth"] = decision_basis_truth.to_dict()
        chart.metadata["decision_basis_truth"] = decision_basis_truth.to_dict()

        def make_decision(status, selected, score, candidates, strike, rr, plan, reasons, classification=None, risk_snapshot=None, intelligence=None):
            intel = intelligence or preflight_intelligence
            decision = StrategyDecision(
                datetime.now(), status, instrument, selected, score, regime, candidates, strike, rr, plan, reasons,
                decision_id=decision_id, market_snapshot_id=market_snapshot_id, option_chain_snapshot_id=chain_snapshot_id,
                data_source=bundle.source, risk_snapshot=risk_snapshot or PortfolioRiskSnapshot(),
                chart_snapshot=chart, professional_context=professional,
                primary_reject_reason=(classification.primary if classification else (intel.primary_reason if not intel.approved else "")),
                secondary_reject_reasons=(classification.secondary if classification else intel.hard_reject_reasons[1:]),
                rejection_stage=(classification.stage if classification else ("TRADE_DECISION_INTELLIGENCE" if not intel.approved else "")),
                rejection_severity=(classification.severity if classification else ("BLOCK" if not intel.approved else "")),
                final_action=("EXECUTE" if status == DecisionStatus.APPROVED else "NO_TRADE"),
                human_explanation=(classification.explanation if classification else (intel.explanation if not intel.approved else "Approved for execution by hard trade intelligence gates")),
                mtf_candles=bundle.mtf,
                decision_intelligence=intel.to_dict(),
            )
            try:
                # Phase 5 truth payloads: display-safe, serializable, and backward compatible.
                decision.selected_strategy = display_strategy(decision.selected_strategy)
                decision.decision_intelligence.setdefault("entry_timing_truth", chain.metadata.get("entry_timing_truth") if isinstance(getattr(chain, "metadata", None), dict) else {})
                decision.decision_intelligence.setdefault("expiry_universe_truth", chain.metadata.get("expiry_universe_truth") if isinstance(getattr(chain, "metadata", None), dict) else {})
                decision.decision_intelligence.setdefault("decision_basis_truth", chain.metadata.get("decision_basis_truth") if isinstance(getattr(chain, "metadata", None), dict) else {})
                decision.decision_intelligence.setdefault("market_time_taxonomy", chain.metadata.get("market_time_taxonomy") if isinstance(getattr(chain, "metadata", None), dict) else {})
                decision.decision_intelligence.setdefault("event_context_truth", market.metadata.get("event_context_truth") if isinstance(getattr(market, "metadata", None), dict) else {})
                decision.decision_intelligence.setdefault("professional_context_truth", chain.metadata.get("professional_context_truth") if isinstance(getattr(chain, "metadata", None), dict) else {})
                decision.decision_intelligence.setdefault("operator_display", {"selected_strategy_display": display_strategy(decision.selected_strategy), **risk_display_fields(decision.risk_snapshot)})
                exe = ((getattr(rr, "scenario_report", {}) or {}).get("executable_pricing") if rr is not None else None)
                if exe:
                    decision.decision_intelligence.setdefault("executable_pricing", exe)
                    decision.decision_intelligence.setdefault("executable_spread_truth", exe)
                    decision.decision_intelligence.setdefault("spread_leg_details", exe.get("leg_details", []))
                    decision.decision_intelligence.setdefault("spread_approval_checks", exe.get("approval_checks", {}))
                    decision.decision_intelligence.setdefault("rr_input_source", "EXECUTABLE_BID_ASK")
                if isinstance(getattr(chain, "metadata", None), dict):
                    if chain.metadata.get("expiry_selection"):
                        decision.decision_intelligence.setdefault("expiry_selection", chain.metadata.get("expiry_selection"))
                    if chain.metadata.get("strike_optimization"):
                        decision.decision_intelligence.setdefault("strike_optimization", chain.metadata.get("strike_optimization"))
                    if chain.metadata.get("executable_spread_truth"):
                        decision.decision_intelligence.setdefault("executable_spread_truth_rows", chain.metadata.get("executable_spread_truth"))
                    if chain.metadata.get("trend_maturity"):
                        decision.decision_intelligence.setdefault("trend_maturity", chain.metadata.get("trend_maturity"))
                    if chain.metadata.get("tradable_opportunity"):
                        decision.decision_intelligence.setdefault("tradable_opportunity", chain.metadata.get("tradable_opportunity"))
            except Exception:
                pass
            self._finalize_strategy_selection_audit(decision)
            return self._attach_strategy_decision_truth(decision, mode=mode, chain=chain, profiler=profiler, function_profiler=function_profiler)

        if not pre_strategy_truth.approved:
            reasons = pre_strategy_truth.to_reasons()
            cls = self.rejector.classify(reasons)
            decision = make_decision(DecisionStatus.NO_TRADE, None, 0, [], None, None, None, reasons, cls, intelligence=preflight_intelligence)
            decision.rejection_stage = pre_strategy_truth.stage
            decision.rejection_severity = pre_strategy_truth.severity
            decision.primary_reject_reason = pre_strategy_truth.primary_reason
            decision.human_explanation = "Decision Truth Guard blocked the cycle before strategy scoring: " + pre_strategy_truth.primary_reason
            decision.decision_intelligence.setdefault("decision_truth_guard", pre_strategy_truth.to_dict())
            return decision

        if not data_ok:
            cls = self.rejector.classify(data_reasons)
            return make_decision(DecisionStatus.NO_TRADE, None, 0, [], None, None, None, data_reasons, cls, intelligence=preflight_intelligence)

        if not volatility_report.approved:
            reasons = volatility_report.reasons or [volatility_report.primary_reason]
            cls = self.rejector.classify(reasons)
            return make_decision(DecisionStatus.NO_TRADE, None, volatility_report.volatility_score, [], None, None, None, reasons, cls, intelligence=preflight_intelligence)

        if not preflight_intelligence.approved:
            cls = self.rejector.classify(preflight_intelligence.hard_reject_reasons or [preflight_intelligence.explanation])
            return make_decision(DecisionStatus.NO_TRADE, None, preflight_intelligence.trade_quality_score, [], None, None, None, preflight_intelligence.hard_reject_reasons, cls, intelligence=preflight_intelligence)

        profiles = self.registry.enabled(self.settings.get("strategy.enabled", []), self.settings.get("strategy.enabled_all", True))
        with profiler.stage("strategy_score"):
            if deadline_context is not None:
                deadline_context.check("strategy_score")
            executable_profiles, skipped_profiles = self._fast_executable_strategy_profiles(profiles, mode)
            executable_profiles, budget_skipped_profiles, strategy_budget_meta = self._budget_cap_strategy_profiles(executable_profiles, deadline_context)
            skipped_profiles.extend(budget_skipped_profiles)
            try:
                profiler._event("STRATEGY_FAST_PREFILTER_COMPLETED", "strategy_score", executable_count=len(executable_profiles), skipped_count=len(skipped_profiles))
                if skipped_profiles:
                    profiler._event("STRATEGY_RESEARCH_SKIPPED_HOT_PATH", "strategy_score", skipped=skipped_profiles[:10])
                if strategy_budget_meta:
                    profiler._event("STRATEGY_LOW_BUDGET_PROFILE_CAP_APPLIED", "strategy_score", **strategy_budget_meta)
            except Exception:
                pass
            with function_profiler.call("strategy_score", "StrategyScorecard.score", module="optionedge_ai.strategy_selection.strategy_scorecard", category="cpu", cache_status="FAST_PREFILTER"):
                candidates = self.scorecard.score(executable_profiles, regime, chain, vol, news, chart, self.settings.get("chart_intelligence.max_score_weight", 15.0), professional_context=professional)
            try:
                profiler._event("STRATEGY_EXECUTABLE_CANDIDATES", "strategy_score", candidates=len(candidates))
                profiler._event("STRATEGY_DEEP_MATRIX_QUEUED", "strategy_score", reason="FULL_REJECTION_MATRIX_BACKGROUND_OR_ON_DEMAND")
            except Exception:
                pass
        remaining_after_score_ms = self._deadline_remaining_ms(deadline_context)
        post_score_min_ms = float(self.settings.get("performance.strategy_post_score_min_remaining_ms", 900) or 900)
        if remaining_after_score_ms is not None and remaining_after_score_ms < post_score_min_ms:
            best_score = max([float(getattr(c, "score", 0.0) or 0.0) for c in candidates] or [preflight_intelligence.trade_quality_score])
            reasons = [
                (
                    "SCAN_BUDGET_GUARD_LOW_REMAINING_AFTER_STRATEGY_SCORE "
                    f"remaining_ms={remaining_after_score_ms:.1f} min_remaining_ms={post_score_min_ms:.1f}; "
                    "order/risk stages were not attempted because the scan would breach the hard SLA."
                )
            ]
            cls = self.rejector.classify(reasons)
            guarded = make_decision(DecisionStatus.NO_TRADE, None, best_score, candidates, None, None, None, reasons, cls, intelligence=preflight_intelligence)
            guarded.decision_intelligence["scan_budget_guard"] = {
                "stage": "AFTER_STRATEGY_SCORE",
                "remaining_ms": round(float(remaining_after_score_ms or 0.0), 3),
                "min_remaining_ms": round(float(post_score_min_ms or 0.0), 3),
                "action": "NO_ORDER_ATTEMPT_RETRY_NEXT_CYCLE",
                "trade_safety_reason": "INSUFFICIENT_TIME_FOR_RISK_AND_EXECUTION_TRUTH",
            }
            try:
                profiler._event("STRATEGY_POST_SCORE_BUDGET_GUARD_BLOCKED_EXECUTION", "strategy_score", **guarded.decision_intelligence["scan_budget_guard"])
            except Exception:
                pass
            return guarded
        # Small-capital strategy optimizer runs before fallback selection so the
        # first attempts favor capital-efficient defined-risk structures. Exact
        # affordability still fails closed later in UnifiedCapitalGate after real
        # broker-resolved legs/lot size are known.
        available_capital_hint = float(self.settings.get("capital.starting_capital", self.settings.get("risk.simulated_capital", 0.0)) or 0.0)
        candidates = self.small_capital_optimizer.rank(candidates, available_capital=available_capital_hint, regime=regime, volatility_report=volatility_report, chain=chain)
        with profiler.stage("strategy_factory"):
            candidates = self.strategy_factory.apply_governance(
                candidates, regime=regime, chain=chain, volatility_report=volatility_report, chart=chart, prediction=prediction_dict,
                mode=mode.value if hasattr(mode, "value") else str(mode),
            )
        with profiler.stage("market_playbook_selection"):
            playbook_inputs = self.market_playbook_classifier.from_runtime(
                regime=regime, chart=chart, market=market, chain=chain,
                volatility_report=volatility_report, prediction=prediction_dict, professional_context=professional,
            )
            playbook_decision = self.market_playbook_classifier.classify(playbook_inputs)
            candidates = self.playbook_strategy_selector.apply(candidates, playbook_decision)
            playbook_payload = playbook_decision.to_dict()
            chain.metadata["market_playbook_decision"] = playbook_payload
            market.metadata["market_playbook_decision"] = playbook_payload
            chart.metadata["market_playbook_decision"] = playbook_payload
        with profiler.stage("strategy_universe_filter"):
            all_strategy_candidates = self._apply_executable_strategy_universe(
                candidates, regime=regime, chart=chart, mode=mode.value if hasattr(mode, "value") else str(mode),
                playbook_decision=playbook_decision,
            )
            chain.metadata["strategy_rejection_matrix"] = self._strategy_rejection_matrix(all_strategy_candidates, regime=regime, chart=chart, playbook_decision=playbook_decision)
            market.metadata["strategy_rejection_matrix"] = chain.metadata["strategy_rejection_matrix"]
            chart.metadata["strategy_rejection_matrix"] = chain.metadata["strategy_rejection_matrix"]
            candidates = sorted(
                all_strategy_candidates,
                key=lambda c: (
                    c.score_breakdown.get("playbook_rank", 999),
                    1 if str(getattr(c, "eligibility_status", "")).upper() in {"REJECTED_BEFORE_SCORING", "NOT_EXECUTABLE", "RESEARCH_ONLY"} else 0,
                    -float(getattr(c, "score", 0.0) or 0.0),
                ),
            )[: self.settings.get("strategy.max_candidates", 8)]

        min_score = float(self.settings.get("strategy.min_final_score", 65.0))
        attempt_reasons: list[str] = []
        best_rejected = None

        # Intelligent fallback selection: do not stop at the first high-scoring candidate
        # if it later fails RR, symbol resolution, risk or entry gates. Continue through
        # the ranked shortlist and execute the first candidate that survives all gates.
        for selected in candidates:
            if getattr(selected, "eligibility_status", "ELIGIBLE") == "REJECTED_BEFORE_SCORING":
                attempt_reasons.append(f"{selected.profile.name}: {selected.primary_reject_reason} - {selected.human_explanation}")
                continue
            if selected.score < min_score:
                attempt_reasons.append(f"{selected.profile.name}: SCORE_BELOW_THRESHOLD score={selected.score:.2f} min={min_score:.2f}")
                continue

            with profiler.stage("candidate_factory_eval"):
                strategy_factory_eval = self.strategy_factory.evaluate_candidate(
                    selected.profile, regime=regime, chain=chain, volatility_report=volatility_report, chart=chart,
                    prediction=prediction_dict, mode=mode.value if hasattr(mode, "value") else str(mode),
                )
            selected.score_breakdown["strategy_factory_score"] = strategy_factory_eval.score
            selected.score_breakdown["strategy_factory_status"] = strategy_factory_eval.status
            selected.score_breakdown["strategy_factory_structure"] = strategy_factory_eval.dashboard_row.get("structure_type", "")
            if not strategy_factory_eval.approved:
                reasons = strategy_factory_eval.blockers or strategy_factory_eval.warnings or ["Strategy Factory 2.0 rejected candidate"]
                cls = self.rejector.classify(reasons, candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or "STRATEGY_FACTORY_REJECTED"
                selected.human_explanation = f"Strategy Factory 2.0 rejected {selected.profile.name}: " + "; ".join(reasons[:3])
                attempt_reasons.append(f"{selected.profile.name}: STRATEGY_FACTORY_2_0 - {selected.human_explanation}")
                best_rejected = best_rejected or (selected, None, None, None, reasons, cls, preflight_intelligence)
                continue

            with profiler.stage("candidate_trade_precheck"):
                candidate_precheck = self.trade_intelligence.evaluate_candidate(
                    instrument=instrument, strategy_profile=selected.profile, market=market, mtf_candles=bundle.mtf,
                    regime=regime, chain=chain, volatility=vol, chart=chart, prediction=prediction_dict,
                    professional_context=professional, mode=mode.value if hasattr(mode, "value") else str(mode),
                )
            selected.score_breakdown["trade_intelligence_pre_score"] = candidate_precheck.trade_quality_score
            selected.score_breakdown["mtf_gate_score"] = candidate_precheck.dashboard_summary.get("checks", [{}])[1].get("score", 0) if candidate_precheck.dashboard_summary.get("checks") else 0
            selected.score_breakdown["adaptive_required_score"] = (candidate_precheck.dashboard_summary.get("adaptive_threshold") or {}).get("required_score")
            selected.score_breakdown["trend_day_type"] = (candidate_precheck.dashboard_summary.get("trend_day_context") or {}).get("trend_day_type")
            selected.score_breakdown["lunch_context"] = (candidate_precheck.dashboard_summary.get("lunch_context") or {}).get("lunch_context")
            selected.score_breakdown["continuation_permission"] = (candidate_precheck.dashboard_summary.get("continuation_permission") or {}).get("continuation_permission")
            selected.score_breakdown["capital_mode"] = (candidate_precheck.dashboard_summary.get("capital_aware") or {}).get("position_rule")
            selected.score_breakdown["premium_quality_score"] = (candidate_precheck.dashboard_summary.get("premium_quality") or {}).get("spread_score")
            selected.score_breakdown["followup_action"] = (candidate_precheck.dashboard_summary.get("trade_followup") or {}).get("followup_action")
            selected.score_breakdown["market_memory"] = (candidate_precheck.dashboard_summary.get("market_memory") or {}).get("memory_state")
            if not candidate_precheck.approved:
                cls = self.rejector.classify(candidate_precheck.hard_reject_reasons or [candidate_precheck.explanation], candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or candidate_precheck.primary_reason
                selected.secondary_reject_reasons = sorted(set(selected.secondary_reject_reasons + candidate_precheck.hard_reject_reasons[1:]))
                selected.human_explanation = candidate_precheck.explanation
                attempt_reasons.append(f"{selected.profile.name}: TRADE_INTELLIGENCE_PRECHECK - {candidate_precheck.explanation}")
                best_rejected = best_rejected or (selected, None, None, None, candidate_precheck.hard_reject_reasons, cls, candidate_precheck)
                continue

            with profiler.stage("lot_size_resolution"):
                lot_size = self._lot_size(instrument, mode=mode)
            if not lot_size or int(lot_size) <= 0:
                reasons = [f"BROKER_LOT_SIZE_UNAVAILABLE for {instrument}: refresh broker instrument master before strike selection/execution"]
                cls = self.rejector.classify(reasons, candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or "BROKER_LOT_SIZE_UNAVAILABLE"
                selected.human_explanation = "Broker-resolved lot size is unavailable; production trading must fail closed instead of guessing quantity."
                attempt_reasons.append(f"{selected.profile.name}: BROKER_LOT_SIZE_UNAVAILABLE - dynamic lot size unavailable")
                best_rejected = best_rejected or (selected, None, None, None, reasons, cls, candidate_precheck)
                continue
            expiry_selection_report = None
            strike_optimization_report = None
            with profiler.stage("strike_selection"):
                expected_move_points = None
                try:
                    if getattr(chain_intel, "expected_move_low", None) is not None and getattr(chain_intel, "expected_move_high", None) is not None:
                        expected_move_points = abs(float(chain_intel.expected_move_high) - float(chain_intel.expected_move_low)) / 2.0
                    elif getattr(volatility_report, "expected_move_pct", None):
                        expected_move_points = float(market.spot_price or 0.0) * float(volatility_report.expected_move_pct or 0.0) / 100.0
                except Exception:
                    expected_move_points = None
                expiry_selection_report = self.expiry_selection.select(
                    chain,
                    strategy_name=selected.profile.name,
                    expected_move_points=expected_move_points,
                    expected_move_pct=getattr(volatility_report, "expected_move_pct", None),
                    prediction=prediction_dict,
                    volatility_report=volatility_report,
                )
                selected.score_breakdown["expiry_selection_status"] = expiry_selection_report.status
                selected.score_breakdown["expiry_selection_score"] = expiry_selection_report.expiry_score
                selected.score_breakdown["expiry_selection_source"] = expiry_selection_report.expiry_source
                selected_chain = self.expiry_selection.chain_for_selected_expiry(chain, expiry_selection_report.selected_expiry) if expiry_selection_report.selected_expiry else chain
                chain.metadata["expiry_selection"] = expiry_selection_report.to_dict()
                if not expiry_selection_report.approved:
                    strategy_factory_strike = self.strategy_factory.build_structure(selected.profile, chain, int(lot_size), evaluation=strategy_factory_eval)
                    strike = strategy_factory_strike or self.strikes.select(selected.profile, chain, lot_size=int(lot_size))
                    if strike is not None:
                        strike.rejected_strikes.append({"stage": "EXPIRY_SELECTION_ENGINE", "reason": "NO_EXPIRY_SAFE", "expiry_selection": expiry_selection_report.to_dict(), "fallback": "FALLBACK_FINAL_STRIKE_ENGINE_USED"})
                else:
                    opt_result = self.strike_optimizer.optimize(
                        strategy_name=selected.profile.name,
                        chain=selected_chain,
                        quantity=int(lot_size),
                        expected_move_points=expected_move_points,
                        support=getattr(chart, "invalidation_level", None),
                        resistance=getattr(chart, "target_level", None),
                        premium_risk_status=str(prediction_dict.get("premium_decay_risk") or "UNKNOWN"),
                        theta_risk_status=str(prediction_dict.get("theta_risk_status") or "UNKNOWN"),
                        capital_available=available_capital_hint,
                    )
                    strike_optimization_report = opt_result
                    chain.metadata["strike_optimization"] = opt_result.to_dict()
                    selected.score_breakdown["strike_optimizer_status"] = opt_result.status
                    selected.score_breakdown["strike_optimizer_candidate_count"] = len(opt_result.candidates)
                    selected.score_breakdown["strike_optimizer_best_score"] = opt_result.selected.score if opt_result.selected else 0.0
                    strike = self.strike_optimizer.to_strike_selection_result(opt_result, liquidity_score=selected_chain.liquidity_score, spread_score=selected_chain.spread_score)
                    if strike is None:
                        strategy_factory_strike = self.strategy_factory.build_structure(selected.profile, selected_chain, int(lot_size), evaluation=strategy_factory_eval)
                        strike = strategy_factory_strike or self.strikes.select(selected.profile, selected_chain, lot_size=int(lot_size))
                        if strike is not None:
                            strike.rejected_strikes.append({"stage": "STRIKE_COMBINATION_OPTIMIZER", "reason": opt_result.status, "optimizer": opt_result.to_dict(), "fallback": "FALLBACK_FINAL_STRIKE_ENGINE_USED"})

            if expiry_selection_report is not None and not expiry_selection_report.approved:
                reasons = ["NO_EXPIRY_SAFE", *[str(r) for r in expiry_selection_report.warnings]]
                for r in expiry_selection_report.rejected_expiries[:4]:
                    reasons.extend(list(r.get("reject_reasons") or []))
                cls = self.rejector.classify(reasons, candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or "NO_EXPIRY_SAFE"
                selected.human_explanation = "ExpirySelectionEngine rejected all available expiries: " + "; ".join(sorted(set(reasons))[:6])
                attempt_reasons.append(f"{selected.profile.name}: NO_EXPIRY_SAFE - {selected.human_explanation}")
                best_rejected = best_rejected or (selected, strike, None, None, reasons, cls, candidate_precheck)
                continue

            if strike_optimization_report is not None and not strike_optimization_report.approved and strike_optimization_report.status != "NO_CANDIDATES":
                reasons = [strike_optimization_report.status]
                for r in strike_optimization_report.rejected_candidates[:6]:
                    reasons.extend(list(r.get("reject_reasons") or []))
                cls = self.rejector.classify(reasons, candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or strike_optimization_report.status
                selected.human_explanation = "StrikeCombinationOptimizer rejected all executable candidates: " + "; ".join(sorted(set(reasons))[:6])
                attempt_reasons.append(f"{selected.profile.name}: {strike_optimization_report.status} - {selected.human_explanation}")
                best_rejected = best_rejected or (selected, strike, None, None, reasons, cls, candidate_precheck)
                continue

            leg_validation = self.spread_leg_validator.validate(strike)
            if not leg_validation.approved:
                reasons = ["SPREAD_LEG_VALIDATION_FAILED", *leg_validation.reasons, *leg_validation.warnings]
                selected.score_breakdown["spread_leg_validation_status"] = leg_validation.status
                selected.score_breakdown["spread_leg_validation_reason"] = leg_validation.primary_reason
                selected.score_breakdown["setup_watch_state"] = "WAIT_FOR_STRUCTURE_REPAIR"
                selected.score_breakdown["setup_watch_next_action"] = "Repair option leg construction before POP/EV, paper execution, or live execution."
                cls = self.rejector.classify(reasons, candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.human_explanation = cls.explanation
                attempt_reasons.append(f"{selected.profile.name}: {cls.primary} - {cls.explanation}")
                best_rejected = best_rejected or (selected, strike, None, None, reasons, cls, candidate_precheck)
                continue

            resolution_ok, resolution_reasons = self._resolve_strike_symbols(strike)
            if self.require_symbol_resolution and not resolution_ok:
                reasons = ["SYMBOL_RESOLUTION_FAILED", *resolution_reasons]
                cls = self.rejector.classify(reasons, candidate=selected)
                self._mark_candidate_final_reject(selected, cls)
                attempt_reasons.append(f"{selected.profile.name}: {cls.primary} - {cls.explanation}")
                best_rejected = best_rejected or (selected, strike, None, None, reasons, cls, candidate_precheck)
                continue

            executable_pricing_report = None
            with profiler.stage("executable_pricing"):
                strike, executable_pricing_report = self.executable_pricing.price_strike_selection(
                    strike,
                    chain,
                    capital_available=available_capital_hint,
                    premium_risk_status=str(prediction_dict.get("premium_decay_risk") or "UNKNOWN"),
                    theta_risk_status=str(prediction_dict.get("theta_risk_status") or "UNKNOWN"),
                )
                selected.score_breakdown["executable_pricing_status"] = "APPROVED" if executable_pricing_report.executable else "UNSAFE"
                selected.score_breakdown["executable_pricing_rr"] = executable_pricing_report.executable_rr or 0.0
                selected.score_breakdown["executable_pricing_fill_quality"] = executable_pricing_report.fill_quality_score
                selected.score_breakdown["executable_spread_truth_status"] = "APPROVED" if executable_pricing_report.executable else "REJECTED"
                selected.score_breakdown["executable_spread_truth_reasons"] = list(executable_pricing_report.reject_reasons or executable_pricing_report.warnings or [])
                selected.score_breakdown["executable_leg_count"] = len(executable_pricing_report.leg_details or [])
                chain.metadata.setdefault("executable_pricing_candidates", []).append(executable_pricing_report.to_dict())
                chain.metadata.setdefault("executable_spread_truth", []).append({
                    "symbol": instrument,
                    "strategy": selected.profile.name,
                    "status": "APPROVED" if executable_pricing_report.executable else "REJECTED",
                    "approval_checks": executable_pricing_report.approval_checks,
                    "leg_details": executable_pricing_report.leg_details,
                    "reject_reasons": executable_pricing_report.reject_reasons,
                    "warnings": executable_pricing_report.warnings,
                    "executable_rr": executable_pricing_report.executable_rr,
                    "max_loss": executable_pricing_report.executable_max_loss,
                    "max_profit": executable_pricing_report.executable_max_profit,
                })
                if not executable_pricing_report.executable:
                    reasons = ["EXECUTABLE_PRICING_UNSAFE", *executable_pricing_report.reject_reasons, *executable_pricing_report.warnings]
                    cls = self.rejector.classify(reasons, candidate=selected)
                    self._mark_candidate_final_reject(selected, cls)
                    selected.primary_reject_reason = selected.primary_reject_reason or "EXECUTABLE_PRICING_UNSAFE"
                    selected.human_explanation = "Executable bid/ask pricing rejected the candidate: " + "; ".join(reasons[:4])
                    attempt_reasons.append(f"{selected.profile.name}: EXECUTABLE_PRICING_UNSAFE - {selected.human_explanation}")
                    best_rejected = best_rejected or (selected, strike, None, None, reasons, cls, candidate_precheck)
                    continue
                with profiler.stage("rr_ev"):
                    rr = self.rr_calc.evaluate(
                    market.spot_price, strike.legs,
                    self.settings.get("risk_reward.minimum_rr", 1.2),
                    self.settings.get("risk_reward.min_probability_of_profit", 0.45),
                    instrument=instrument,
                    strategy=selected.profile.name,
                    chain=chain,
                    volatility_report=volatility_report.to_dict() if hasattr(volatility_report, "to_dict") else volatility_report,
                )
                rr.scenario_report.setdefault("executable_pricing", executable_pricing_report.to_dict())
                rr.scenario_report["rr_input_source"] = "EXECUTABLE_BID_ASK"
                if executable_pricing_report.executable_rr is not None:
                    rr.cost_adjusted_rr = executable_pricing_report.executable_rr
                    rr.rr_ratio = round(float(executable_pricing_report.executable_rr), 2)
                if executable_pricing_report.executable_max_loss is not None:
                    rr.max_loss = executable_pricing_report.executable_max_loss
                if executable_pricing_report.executable_max_profit is not None:
                    rr.max_profit = executable_pricing_report.executable_max_profit
                with profiler.stage("pop_ev_audit"):
                    pop_ev_audit = self.pop_ev_auditor.audit(rr, chain=chain, strike=strike, strategy=selected.profile.name, instrument=instrument)
            selected.score_breakdown["pop_ev_audit_status"] = pop_ev_audit.status
            selected.score_breakdown["pop_ev_audit_reason"] = pop_ev_audit.primary_reason
            selected.score_breakdown["pop_ev_audit_next_action"] = pop_ev_audit.next_action
            if not pop_ev_audit.approved:
                rr.primary_reject_reason = rr.primary_reject_reason or pop_ev_audit.primary_reason
                rr.secondary_reject_reasons = sorted(set(list(getattr(rr, "secondary_reject_reasons", []) or []) + pop_ev_audit.reasons + pop_ev_audit.warnings))
                rr.rejection_stage = "RISK_REWARD_DATA_AUDIT"
                rr.rejection_severity = pop_ev_audit.severity

            if bool(self.settings.get("ai_shadow.enabled", True)) and not bool(self.settings.get("performance.market_fast_mode_skip_ai_shadow", True)):
                with profiler.stage("candidate_ai_shadow"):
                    try:
                        candidate_ai_report = self.ai_shadow_engine.evaluate_pipeline(
                            instrument=instrument, mode=mode.value if hasattr(mode, "value") else str(mode),
                            market=market, chain=chain, volatility_report=volatility_report, regime=regime, chart=chart,
                            prediction=prediction_dict, strategy=selected.profile.name, candidate=selected, rr=rr,
                            strategy_score=selected.score,
                        )
                        selected.score_breakdown["ai_shadow_confidence"] = candidate_ai_report.confidence
                        selected.score_breakdown["ai_shadow_entry_quality"] = candidate_ai_report.entry_quality
                        selected.score_breakdown["ai_shadow_breakout_probability"] = candidate_ai_report.breakout_probability
                        selected.score_breakdown["ai_shadow_slippage_risk"] = candidate_ai_report.slippage_risk
                        selected.score_breakdown["ai_shadow_false_breakout_probability"] = candidate_ai_report.false_breakout_probability
                        selected.score_breakdown["ai_shadow_action"] = candidate_ai_report.recommended_action
                        selected.score_breakdown["ai_shadow_authority"] = candidate_ai_report.authority
                        chain.metadata.setdefault("ai_shadow_candidates", []).append(candidate_ai_report.to_dict())
                    except Exception as exc:
                        selected.score_breakdown["ai_shadow_error"] = repr(exc)
            else:
                profiler.skip_stage("candidate_ai_shadow", "MARKET_FAST_MODE_SKIP")
            with profiler.stage("proposed_greeks"):
                proposed_greeks = self.institutional_greeks.build_full_snapshot(instrument, market.spot_price, market.future_price, {chain.expiry: chain.strikes}, proposed_legs=strike.legs, regime=regime.primary_regime.value)
            chain.metadata["proposed_trade_greeks"] = proposed_greeks
            with profiler.stage("portfolio_snapshot"):
                portfolio_snapshot: PortfolioRiskSnapshot = self.portfolio.snapshot(strike.legs, instrument=instrument, strategy=selected.profile.name)
            portfolio_snapshot.net_delta = proposed_greeks.net_delta
            portfolio_snapshot.net_gamma = proposed_greeks.net_gamma
            portfolio_snapshot.net_theta = proposed_greeks.net_theta
            portfolio_snapshot.net_vega = proposed_greeks.net_vega

            with profiler.stage("risk_approval"):
                risk_ok, risk_reasons = self.risk.check(strike, rr, chain, news, portfolio_snapshot, data_reasons)
            if not risk_ok or not rr.approved:
                reasons = risk_reasons + ([] if rr.reason in risk_reasons else [rr.reason])
                cls = self.rejector.classify(reasons, rr, selected)
                rr.primary_reject_reason = rr.primary_reject_reason or cls.primary
                rr.secondary_reject_reasons = sorted(set(rr.secondary_reject_reasons + cls.secondary))
                rr.rejection_stage = cls.stage
                rr.rejection_severity = cls.severity
                self._mark_candidate_final_reject(selected, cls)
                attempt_reasons.append(f"{selected.profile.name}: {cls.primary} - {cls.explanation}")
                best_rejected = best_rejected or (selected, strike, rr, portfolio_snapshot, reasons, cls, candidate_precheck)
                continue

            with profiler.stage("entry_timing"):
                trend_maturity = self.trend_maturity_detector.evaluate(
                    instrument=instrument, strategy_name=selected.profile.name, market=market, chart=chart,
                    mtf_candles=bundle.mtf, prediction=prediction_dict, rr=rr, chain=chain, strike=strike,
                )
                tradable_opportunity = self.tradable_opportunity_engine.evaluate(
                    instrument=instrument, strategy_name=selected.profile.name,
                    market_view=str(getattr(chart, "final_direction", "UNKNOWN") or "UNKNOWN"), chart=chart,
                    prediction=prediction_dict, rr=rr, executable_pricing=executable_pricing_report,
                    data_ok=data_ok, data_reasons=data_reasons, trend_maturity=trend_maturity,
                )
            chain.metadata["trend_maturity"] = trend_maturity.to_dict()
            chain.metadata["tradable_opportunity"] = tradable_opportunity.to_dict()
            market.metadata["trend_maturity"] = trend_maturity.to_dict()
            market.metadata["tradable_opportunity"] = tradable_opportunity.to_dict()
            chart.metadata["trend_maturity"] = trend_maturity.to_dict()
            chart.metadata["tradable_opportunity"] = tradable_opportunity.to_dict()
            selected.score_breakdown["trend_maturity_status"] = trend_maturity.status
            selected.score_breakdown["late_entry_status"] = trend_maturity.status
            selected.score_breakdown["tradable_opportunity_status"] = tradable_opportunity.status
            selected.score_breakdown["tradability_score"] = tradable_opportunity.tradability_score
            selected.score_breakdown["direction_score"] = tradable_opportunity.direction_score
            selected.score_breakdown["tradable_next_action"] = tradable_opportunity.next_action
            if not tradable_opportunity.approved:
                reasons = [tradable_opportunity.status, *tradable_opportunity.reasons, *tradable_opportunity.warnings]
                cls = self.rejector.classify(reasons, rr, selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or tradable_opportunity.status
                selected.secondary_reject_reasons = sorted(set(selected.secondary_reject_reasons + tradable_opportunity.reasons[1:] + tradable_opportunity.warnings))
                selected.human_explanation = tradable_opportunity.next_action or cls.explanation
                attempt_reasons.append(f"{selected.profile.name}: {tradable_opportunity.status} - {tradable_opportunity.next_action}")
                best_rejected = best_rejected or (selected, strike, rr, portfolio_snapshot, reasons, cls, candidate_precheck)
                continue

            with profiler.stage("final_truth"):
                final_truth = self.decision_truth_guard.evaluate_final_candidate(
                    bundle=bundle, market=market, chain=chain, selected=selected, strike=strike, rr=rr,
                    prediction=prediction_dict, mode=mode.value if hasattr(mode, "value") else str(mode),
                )
            selected.score_breakdown["decision_truth_guard_status"] = "APPROVED" if final_truth.approved else "REJECTED"
            selected.score_breakdown["decision_truth_guard_stage"] = final_truth.stage
            selected.score_breakdown["decision_truth_guard_reason"] = final_truth.primary_reason
            chain.metadata.setdefault("decision_truth_guard_final", []).append(final_truth.to_dict())
            if not final_truth.approved:
                reasons = final_truth.to_reasons()
                cls = self.rejector.classify(reasons, rr, selected)
                rr.primary_reject_reason = rr.primary_reject_reason or cls.primary
                rr.secondary_reject_reasons = sorted(set(list(getattr(rr, "secondary_reject_reasons", []) or []) + cls.secondary))
                rr.rejection_stage = final_truth.stage
                rr.rejection_severity = final_truth.severity
                self._mark_candidate_final_reject(selected, cls)
                attempt_reasons.append(f"{selected.profile.name}: DECISION_TRUTH_GUARD - {final_truth.primary_reason}")
                best_rejected = best_rejected or (selected, strike, rr, portfolio_snapshot, reasons, cls, candidate_precheck)
                continue

            with profiler.stage("entry_timing"):
                entry = self.entry_exit.build_entry(market.spot_price, rr, selected.profile.name, chart)
            with profiler.stage("exit_intelligence"):
                exit_plan = self.entry_exit.build_exit_plan(selected.profile.name, rr)
            if not entry.approved:
                reasons = [entry.reason]
                cls = self.rejector.classify(reasons, rr, selected)
                self._mark_candidate_final_reject(selected, cls)
                attempt_reasons.append(f"{selected.profile.name}: {cls.primary} - {cls.explanation}")
                best_rejected = best_rejected or (selected, strike, rr, portfolio_snapshot, reasons, cls, candidate_precheck)
                continue

            final_intelligence = self.trade_intelligence.evaluate_candidate(
                instrument=instrument, strategy_profile=selected.profile, market=market, mtf_candles=bundle.mtf,
                regime=regime, chain=chain, volatility=vol, chart=chart, prediction=prediction_dict,
                professional_context=professional, strike=strike, rr=rr, portfolio_snapshot=portfolio_snapshot,
                risk_ok=risk_ok, risk_reasons=risk_reasons, entry_signal=entry, mode=mode.value if hasattr(mode, "value") else str(mode),
            )
            selected.score_breakdown["trade_quality_score"] = final_intelligence.trade_quality_score
            selected.score_breakdown["trade_intelligence_action"] = final_intelligence.action
            selected.score_breakdown["adaptive_required_score"] = (final_intelligence.dashboard_summary.get("adaptive_threshold") or {}).get("required_score")
            selected.score_breakdown["adaptive_required_execute_score"] = (final_intelligence.dashboard_summary.get("adaptive_threshold") or {}).get("required_execute_score")
            selected.score_breakdown["trend_day_type"] = (final_intelligence.dashboard_summary.get("trend_day_context") or {}).get("trend_day_type")
            selected.score_breakdown["lunch_context"] = (final_intelligence.dashboard_summary.get("lunch_context") or {}).get("lunch_context")
            selected.score_breakdown["continuation_permission"] = (final_intelligence.dashboard_summary.get("continuation_permission") or {}).get("continuation_permission")
            selected.score_breakdown["capital_mode"] = (final_intelligence.dashboard_summary.get("capital_aware") or {}).get("position_rule")
            selected.score_breakdown["premium_quality_score"] = (final_intelligence.dashboard_summary.get("premium_quality") or {}).get("spread_score")
            selected.score_breakdown["followup_action"] = (final_intelligence.dashboard_summary.get("trade_followup") or {}).get("followup_action")
            selected.score_breakdown["market_memory"] = (final_intelligence.dashboard_summary.get("market_memory") or {}).get("memory_state")
            selected.score_breakdown["scaling_policy"] = (final_intelligence.dashboard_summary.get("position_scaling") or {}).get("scaling_policy")
            selected.final_trade_score = min(float(selected.final_trade_score or selected.score), final_intelligence.trade_quality_score)
            selected.score = min(float(selected.score), final_intelligence.trade_quality_score)
            adaptive_required = float((final_intelligence.dashboard_summary.get("adaptive_threshold") or {}).get("required_execute_score") or self.settings.get("trade_intelligence.min_execute_score", 85.0))
            allowed_actions = {"ALLOW", "ALLOW_REDUCED_SIZE"}
            execution_allowed = final_intelligence.approved and final_intelligence.action in allowed_actions and final_intelligence.trade_quality_score >= adaptive_required
            if not execution_allowed:
                reasons = final_intelligence.hard_reject_reasons or [final_intelligence.explanation, f"Final action is {final_intelligence.action}; execution requires adaptive action {sorted(allowed_actions)} and score >= {adaptive_required}"]
                cls = self.rejector.classify(reasons, rr, selected)
                self._mark_candidate_final_reject(selected, cls)
                selected.primary_reject_reason = selected.primary_reject_reason or final_intelligence.primary_reason
                selected.secondary_reject_reasons = sorted(set(selected.secondary_reject_reasons + final_intelligence.hard_reject_reasons[1:]))
                selected.human_explanation = final_intelligence.explanation
                attempt_reasons.append(f"{selected.profile.name}: INSTITUTIONAL_EXECUTION_GATE - {final_intelligence.explanation}")
                best_rejected = best_rejected or (selected, strike, rr, portfolio_snapshot, reasons, cls, final_intelligence)
                continue

            exit_plan = self.trade_intelligence.enrich_exit_plan(exit_plan, selected.profile.name, final_intelligence)
            plan = ExecutionPlan(mode, selected.profile.name, instrument, strike.legs, OrderType.LIMIT, self.settings.get("instruments.product", "MIS"), entry, rr, selected.reasons + chart.reasons[:5] + final_intelligence.warnings[:5], exit_plan, decision_id)
            try:
                setattr(plan, "metadata", {
                    "regime": regime.primary_regime.value if hasattr(regime.primary_regime, "value") else str(regime.primary_regime),
                    "trade_quality_score": final_intelligence.trade_quality_score,
                    "expected_move_pct": volatility_report.expected_move_pct,
                    "atm_iv": volatility_report.atm_iv,
                    "realized_vol": volatility_report.realized_vol,
                    "iv_rank": volatility_report.iv_rank,
                    "iv_percentile": volatility_report.iv_percentile,
                    "liquidity_score": getattr(chain, "liquidity_score", 0.0),
                    "small_capital_pre_rank_score": selected.score_breakdown.get("small_capital_pre_rank_score", 0.0),
                    "strategy_factory_score": selected.score_breakdown.get("strategy_factory_score", 0.0),
                    "strategy_factory_status": selected.score_breakdown.get("strategy_factory_status", ""),
                    "strategy_factory_structure": selected.score_breakdown.get("strategy_factory_structure", ""),
                    "ai_shadow_confidence": selected.score_breakdown.get("ai_shadow_confidence", 0.0),
                    "ai_shadow_entry_quality": selected.score_breakdown.get("ai_shadow_entry_quality", 0.0),
                    "ai_shadow_action": selected.score_breakdown.get("ai_shadow_action", "OBSERVE_ONLY"),
                    "ai_shadow_authority": selected.score_breakdown.get("ai_shadow_authority", "SHADOW_ONLY"),
                    "decision_truth_guard": final_truth.to_dict(),
                })
            except Exception:
                pass
            return make_decision(DecisionStatus.APPROVED, selected.profile.name, final_intelligence.trade_quality_score, candidates, strike, rr, plan, selected.reasons, None, portfolio_snapshot, intelligence=final_intelligence)

        blocker_breakdown = self._strategy_blocker_breakdown(candidates, attempt_reasons)
        chain.metadata["strategy_blocker_breakdown"] = blocker_breakdown
        market.metadata["strategy_blocker_breakdown"] = blocker_breakdown
        chart.metadata["strategy_blocker_breakdown"] = blocker_breakdown
        if best_rejected:
            selected, strike, rr, portfolio_snapshot, reasons, cls, intelligence = best_rejected
            if portfolio_snapshot is None:
                portfolio_snapshot = PortfolioRiskSnapshot.not_evaluated("NO_APPROVED_EXECUTABLE_STRATEGY")
            decision = make_decision(DecisionStatus.REJECTED, selected.profile.name, selected.score, candidates, strike, rr, None, reasons + ["NO_APPROVED_EXECUTABLE_STRATEGY", "Candidate fallback exhausted", *attempt_reasons[:6]], cls, portfolio_snapshot, intelligence=intelligence)
            decision.decision_intelligence.setdefault("strategy_blocker_breakdown", blocker_breakdown)
            return decision

        top_reasons = attempt_reasons or ["NO_APPROVED_EXECUTABLE_STRATEGY", "No strategy passed minimum score"]
        best_name = candidates[0].profile.name if candidates else "NO_STRATEGY_CANDIDATE"
        cls = self.rejector.classify(["NO_APPROVED_EXECUTABLE_STRATEGY", *top_reasons], candidate=candidates[0] if candidates else None)
        decision = make_decision(DecisionStatus.NO_TRADE, best_name, candidates[0].score if candidates else 0, candidates, None, None, None, top_reasons, cls, PortfolioRiskSnapshot.not_evaluated("NO_APPROVED_EXECUTABLE_STRATEGY"), intelligence=preflight_intelligence)
        decision.decision_intelligence.setdefault("strategy_blocker_breakdown", blocker_breakdown)
        return decision


    def _executable_strategy_names(self) -> set[str]:
        configured = self.settings.get("strategy.executable.enabled", []) or []
        if configured:
            return {str(x).strip() for x in configured if str(x).strip()}
        return {
            "bull_call_spread", "bear_put_spread", "debit_spread_momentum",
            "bear_call_spread", "bull_put_spread", "iron_condor", "iron_fly",
        }

    def _blocked_executable_strategy_names(self) -> set[str]:
        configured = self.settings.get("strategy.executable.blocked", []) or []
        blocked = {str(x).strip() for x in configured if str(x).strip()}
        blocked.update({
            "gamma_scalping", "synthetic_future_arbitrage", "ratio_spread",
            "expiry_pinning", "delta_neutral_short_straddle", "delta_neutral_short_strangle",
        })
        return blocked

    def _derive_strategy_context(self, regime: RegimeSnapshot, chart: ChartIntelligenceSnapshot, playbook_decision=None) -> str:
        if playbook_decision is None:
            try:
                payload = (getattr(chart, "metadata", {}) or {}).get("market_playbook_decision") or {}
                pb = str(payload.get("selected_market_playbook") or "").upper()
                if pb:
                    return pb
            except Exception:
                pass
        else:
            try:
                return str(playbook_decision.playbook_id).upper()
            except Exception:
                pass
        reg = str(regime.primary_regime.value if hasattr(regime.primary_regime, "value") else regime.primary_regime).upper()
        direction = str(getattr(chart, "final_direction", "") or "").upper()
        segment = str(getattr(regime, "time_segment", "") or "").upper()
        if reg == "HIGH_VOL" and direction == "BEARISH":
            return "CHOPPY_HIGH_VOL_WAIT" if "LUNCH" in segment else "BEARISH_DIRECTIONAL_HIGH_VOL"
        if reg == "HIGH_VOL" and direction == "BULLISH":
            return "CHOPPY_HIGH_VOL_WAIT" if "LUNCH" in segment else "BULLISH_DIRECTIONAL_HIGH_VOL"
        return f"{reg}_{direction}".strip("_") or "UNKNOWN"

    def _apply_executable_strategy_universe(self, candidates: list, *, regime: RegimeSnapshot, chart: ChartIntelligenceSnapshot, mode: str, playbook_decision=None) -> list:
        """Keep all research candidates but mark/sort PAPER/LIVE executable eligibility.

        v11.28.101 root fix: StrategyRegistry may include all 20 research
        strategies, but PAPER/LIVE final ranking must not prioritize dynamic
        hedge, undefined-risk, or not-executor-ready structures over small-capital
        defined-risk spreads.  This method preserves every candidate for the full
        audit matrix while making non-executable candidates ineligible for final
        execution selection.
        """
        executable = self._executable_strategy_names()
        blocked = self._blocked_executable_strategy_names()
        context = self._derive_strategy_context(regime, chart, playbook_decision=playbook_decision)
        direction = str(getattr(chart, "final_direction", "") or "").upper()
        for c in candidates:
            name = str(getattr(c.profile, "name", ""))
            c.score_breakdown["strategy_context"] = context
            c.score_breakdown["research_allowed"] = True
            c.score_breakdown["execution_allowed"] = name in executable and name not in blocked
            c.score_breakdown["small_capital_allowed"] = c.score_breakdown["execution_allowed"]
            c.score_breakdown["selected_strategy_source"] = "RESEARCH_UNIVERSE"
            if name in blocked or name not in executable:
                c.eligibility_status = "REJECTED_BEFORE_SCORING"
                if name == "gamma_scalping" or str(getattr(c.profile, "risk_type", "")).upper() == "DYNAMIC_HEDGE":
                    c.primary_reject_reason = "DYNAMIC_HEDGE_RUNTIME_NOT_READY"
                    c.human_explanation = "Research-only dynamic hedge strategy; not enabled for small-capital PAPER/LIVE execution."
                else:
                    c.primary_reject_reason = "STRATEGY_NOT_EXECUTION_ENABLED"
                    c.human_explanation = "Strategy is retained for research/audit but excluded from the PAPER/LIVE executable universe."
                c.rejection_stage = "STRATEGY_EXECUTABLE_UNIVERSE"
                c.rejection_severity = "BLOCK"
                c.score_breakdown["execution_block_reason"] = c.primary_reject_reason
            # Controlled professional context boost: HIGH_VOL + directional chart
            # should prefer defined-risk directional candidates, not gamma/dynamic
            # hedge or far-expiry strategies.
            if context == "BEARISH_DIRECTIONAL_HIGH_VOL" and name in {"bear_put_spread", "debit_spread_momentum", "bear_call_spread"}:
                c.score = float(c.score or 0.0) + 8.0
                c.score_breakdown["directional_high_vol_boost"] = 8.0
            elif context == "BULLISH_DIRECTIONAL_HIGH_VOL" and name in {"bull_call_spread", "debit_spread_momentum", "bull_put_spread"}:
                c.score = float(c.score or 0.0) + 8.0
                c.score_breakdown["directional_high_vol_boost"] = 8.0
            if "LUNCH" in context and name in {"bear_call_spread", "bull_put_spread", "iron_condor", "iron_fly"}:
                c.score_breakdown["lunch_chop_requires_extra_confirmation"] = True
        return candidates

    def _strategy_rejection_matrix(self, candidates: list, *, regime: RegimeSnapshot, chart: ChartIntelligenceSnapshot, playbook_decision=None) -> list[dict[str, Any]]:
        rows = []
        context = self._derive_strategy_context(regime, chart, playbook_decision=playbook_decision)
        executable = self._executable_strategy_names()
        blocked = self._blocked_executable_strategy_names()
        direction = str(getattr(chart, "final_direction", "") or "UNKNOWN")
        for idx, c in enumerate(sorted(candidates, key=lambda x: -float(getattr(x, "score", 0.0) or 0.0)), start=1):
            name = str(getattr(c.profile, "name", "UNKNOWN"))
            execution_allowed = name in executable and name not in blocked
            status = str(getattr(c, "eligibility_status", "ELIGIBLE") or "ELIGIBLE")
            final_code = str(getattr(c, "primary_reject_reason", "") or ("PENDING_GATE_EVALUATION" if execution_allowed else "STRATEGY_NOT_EXECUTION_ENABLED"))
            rows.append({
                "strategy_name": name,
                "family": str(getattr(getattr(c.profile, "family", ""), "value", getattr(c.profile, "family", ""))),
                "risk_type": str(getattr(c.profile, "risk_type", "")),
                "research_allowed": True,
                "execution_allowed": execution_allowed,
                "small_capital_allowed": execution_allowed,
                "candidate_generated": True,
                "rank_before_filter": idx,
                "rank_after_filter": getattr(c, "rank", 0) or idx,
                "market_context_match": context,
                "direction_match": direction,
                "regime_match": str(regime.primary_regime.value if hasattr(regime.primary_regime, "value") else regime.primary_regime),
                "time_segment_allowed": str(getattr(regime, "time_segment", "UNKNOWN")),
                "required_data_available": True,
                "far_expiry_required": name in {"calendar_spread", "diagonal_spread"},
                "far_expiry_available": None,
                "liquidity_ok": c.score_breakdown.get("liquidity_ok", None),
                "spread_ok": c.score_breakdown.get("spread_ok", None),
                "premium_ok": c.score_breakdown.get("premium_ok", None),
                "rr_ok": c.score_breakdown.get("rr_ok", None),
                "capital_ok": c.score_breakdown.get("capital_ok", None),
                "factory_score": c.score_breakdown.get("strategy_factory_score", 0.0),
                "required_factory_score": c.score_breakdown.get("required_factory_score", 0.0),
                "trade_quality_score": c.score_breakdown.get("trade_quality_score", c.score),
                "required_trade_quality_score": c.score_breakdown.get("adaptive_required_score", 0.0),
                "final_status": status,
                "final_reject_code": final_code,
                "human_reason": str(getattr(c, "human_explanation", "") or final_code),
                "playbook_id": context,
                "playbook_rank": c.score_breakdown.get("playbook_rank", 999),
                "playbook_preferred": bool(c.score_breakdown.get("playbook_preferred", False)),
                "playbook_secondary": bool(c.score_breakdown.get("playbook_secondary", False)),
                "playbook_conditional": bool(c.score_breakdown.get("playbook_conditional", False)),
                "playbook_blocked": bool(c.score_breakdown.get("playbook_blocked", False)),
                "playbook_hard_blocked": bool(c.score_breakdown.get("playbook_hard_blocked", False)),
                "blocked_by_playbook_reason": c.score_breakdown.get("blocked_by_playbook_reason", ""),
                "wait_condition_reason": c.score_breakdown.get("wait_condition_reason", ""),
                "no_trade_condition_reason": c.score_breakdown.get("no_trade_condition_reason", ""),
                "executable_universe_allowed": execution_allowed,
                "spread_truth_status": c.score_breakdown.get("spread_truth_status", "PENDING"),
                "risk_status": c.score_breakdown.get("risk_status", "PENDING"),
            })
        return rows

    def _finalize_strategy_selection_audit(self, decision: StrategyDecision) -> None:
        candidates = list(getattr(decision, "candidates", []) or [])
        matrix = []
        try:
            matrix = ((getattr(decision.chart_snapshot, "metadata", {}) or {}).get("strategy_rejection_matrix") or [])
        except Exception:
            matrix = []
        decision.strategy_rejection_matrix = list(matrix or [])
        decision.decision_intelligence.setdefault("strategy_rejection_matrix", decision.strategy_rejection_matrix)
        playbook_payload = {}
        try:
            playbook_payload = ((getattr(decision.chart_snapshot, "metadata", {}) or {}).get("market_playbook_decision") or {})
        except Exception:
            playbook_payload = {}
        if playbook_payload:
            decision.decision_intelligence.setdefault("market_playbook_decision", playbook_payload)
            for key in (
                "selected_market_playbook", "selected_market_playbook_name", "selected_market_playbook_reason",
                "playbook_confidence", "playbook_inputs", "preferred_strategies_from_playbook",
                "secondary_strategies_from_playbook", "conditional_strategies_from_playbook",
                "blocked_strategies_from_playbook", "hard_blocked_strategies_from_playbook",
                "wait_conditions_triggered", "no_trade_conditions_triggered", "dashboard_playbook_explanation",
            ):
                if key in playbook_payload:
                    decision.decision_intelligence.setdefault(key, playbook_payload.get(key))
            decision.decision_intelligence.setdefault("final_strategy_priority_order", [
                str(getattr(getattr(c, "profile", None), "name", "UNKNOWN")) for c in sorted(candidates, key=lambda c: c.score_breakdown.get("playbook_rank", 999))
            ])
        approved = getattr(decision, "execution_plan", None) is not None and getattr(decision, "status", None) == DecisionStatus.APPROVED
        if approved:
            decision.selected_strategy = decision.selected_strategy or getattr(decision.execution_plan, "strategy_name", "APPROVED_STRATEGY")
            decision.selected_strategy_source = "APPROVED_EXECUTABLE"
            decision.strategy_approval_status = "APPROVED"
            decision.approved_executable_strategy = str(decision.selected_strategy)
            decision.best_rejected_strategy = ""
            decision.final_trade_status = "APPROVED"
            decision.decision_intelligence.setdefault("approved_executable_strategy", decision.approved_executable_strategy)
            decision.decision_intelligence.setdefault("final_trade_score", decision.final_score)
            return
        # No approved execution plan: preserve best attempted strategy for audit.
        best = None
        if candidates:
            best = max(candidates, key=lambda c: float(getattr(c, "score", 0.0) or 0.0))
        if not getattr(decision, "selected_strategy", None):
            decision.selected_strategy = str(getattr(getattr(best, "profile", None), "name", "NO_STRATEGY_CANDIDATE")) if best is not None else "NO_STRATEGY_CANDIDATE"
        decision.best_rejected_strategy = str(decision.selected_strategy or "NO_STRATEGY_CANDIDATE")
        decision.selected_strategy_source = "BEST_REJECTED_CANDIDATE" if best is not None else "NO_CANDIDATE"
        decision.strategy_approval_status = "REJECTED" if best is not None else "NOT_AVAILABLE"
        decision.approved_executable_strategy = ""
        decision.final_trade_status = "NO_TRADE"
        if getattr(decision, "risk_snapshot", None) is None or getattr(decision.risk_snapshot, "approved", False):
            decision.risk_snapshot = PortfolioRiskSnapshot.not_evaluated("NO_APPROVED_EXECUTABLE_STRATEGY")
        decision.decision_intelligence.setdefault("selected_strategy_source", decision.selected_strategy_source)
        decision.decision_intelligence.setdefault("strategy_approval_status", decision.strategy_approval_status)
        decision.decision_intelligence.setdefault("best_rejected_strategy", decision.best_rejected_strategy)
        decision.decision_intelligence.setdefault("approved_executable_strategy", "")
        decision.decision_intelligence.setdefault("final_trade_status", "NO_TRADE")
        decision.decision_intelligence.setdefault("market_setup_score", decision.final_score)
        decision.decision_intelligence.setdefault("best_candidate_score", float(getattr(best, "score", decision.final_score) or 0.0) if best is not None else 0.0)
        decision.decision_intelligence.setdefault("approved_executable_strategy_score", None)
        decision.decision_intelligence.setdefault("final_trade_score", 0.0)



    def _attach_strategy_decision_truth(self, decision: StrategyDecision, *, mode: TradingMode, chain: OptionChainSnapshot | None, profiler: DecisionLatencyProfiler, function_profiler: HotPathFunctionProfiler | None = None) -> StrategyDecision:
        """Attach Phase 1A proof-only decision truth without changing behavior."""
        latency_summary = profiler.finish()
        side_effect_started = time.perf_counter()
        truth = self.decision_truth_builder.build_strategy_decision_truth(
            decision=decision,
            mode=mode.value if hasattr(mode, "value") else str(mode),
            chain=chain,
            latency_summary=latency_summary,
        )
        truth_payload = truth.to_dict()
        snapshot_envelope = decision.decision_intelligence.get("decision_snapshot_envelope")
        if not snapshot_envelope and getattr(self, "_last_decision_snapshot_envelope", None) is not None:
            try:
                snapshot_envelope = self._last_decision_snapshot_envelope.to_dict()
            except Exception:
                snapshot_envelope = None
        if snapshot_envelope:
            decision.decision_intelligence.setdefault("decision_snapshot_envelope", snapshot_envelope)
            truth_payload["decision_snapshot_envelope"] = snapshot_envelope
        repair_metrics = {}
        try:
            repair_metrics = self.api_repair_scheduler.metrics()
        except Exception:
            repair_metrics = {}
        versioned_state_metrics = {}
        try:
            versioned_state_metrics = self.versioned_state_store.metrics()
        except Exception:
            versioned_state_metrics = {}
        coalescer_metrics = {}
        try:
            coalescer_metrics = self.decision_request_coalescer.metrics()
        except Exception:
            coalescer_metrics = {}
        if versioned_state_metrics:
            decision.decision_intelligence.setdefault("versioned_state_store_metrics", versioned_state_metrics)
            truth_payload["versioned_state_store_metrics"] = versioned_state_metrics
        if coalescer_metrics:
            decision.decision_intelligence.setdefault("decision_request_coalescer_metrics", coalescer_metrics)
            truth_payload["decision_request_coalescer_metrics"] = coalescer_metrics
        if repair_metrics:
            repair_payload = {
                "submit_results": list(getattr(self, "_last_api_repair_submit_results", []) or []),
                "metrics": repair_metrics,
                "current_decision_waits_for_repair": False,
            }
            decision.decision_intelligence.setdefault("api_repair_scheduler", repair_payload)
            truth_payload["api_repair_scheduler"] = repair_payload
        decision.decision_intelligence.setdefault("strategy_decision_truth", truth_payload)
        decision.decision_intelligence.setdefault("decision_latency_summary", latency_summary.to_dict())
        decision.decision_intelligence.setdefault("phase_1a_proof_only", True)
        if function_profiler is not None:
            decision.decision_intelligence.setdefault("hot_path_function_profile", function_profiler.summary())
            decision.decision_intelligence.setdefault("hot_path_top_slow_calls", function_profiler.top_calls())
            decision.decision_intelligence.setdefault("hot_path_violations", function_profiler.violations())
        try:
            token = self._decision_request_tokens_by_decision_id.pop(str(getattr(decision, "decision_id", "") or ""), None)
            if token is not None:
                completion = self.decision_request_coalescer.complete(
                    token,
                    decision_id=str(getattr(decision, "decision_id", "") or ""),
                    status=str(getattr(getattr(decision, "status", None), "value", getattr(decision, "status", "UNKNOWN"))),
                )
                decision.decision_intelligence.setdefault("decision_request_status", completion.to_dict())
                truth_payload["decision_request_status"] = completion.to_dict()
        except Exception:
            pass
        try:
            log_status = self.decision_truth_logger.log_async(truth_payload)
            decision.decision_intelligence.setdefault("decision_truth_log_status", log_status)
            decision.decision_intelligence.setdefault("decision_truth_logger_metrics", self.decision_truth_logger.metrics())
        except Exception as exc:
            decision.decision_intelligence.setdefault("decision_truth_log_status", f"LOG_ERROR:{exc!r}")
        side_effect_elapsed = round((time.perf_counter() - side_effect_started) * 1000.0, 3)
        decision.decision_intelligence.setdefault("post_decision_truth_attach_ms", side_effect_elapsed)
        decision.decision_intelligence.setdefault("post_decision_logging_contract", "SIDE_EFFECT_NON_BLOCKING_NOT_TRADING_CORE")
        return decision

    def _mark_candidate_final_reject(self, candidate, classification) -> None:
        """Annotate candidate-level audit rows with the final gate that rejected it."""
        candidate.eligibility_status = "FINAL_GATE_REJECTED"
        candidate.rejection_stage = classification.stage
        candidate.primary_reject_reason = classification.primary
        candidate.secondary_reject_reasons = classification.secondary
        candidate.rejection_severity = classification.severity
        candidate.human_explanation = classification.explanation
        try:
            watch = self.trade_setup_watch.evaluate(
                instrument=getattr(candidate.profile, "instrument", "") or getattr(candidate, "instrument", ""),
                strategy=getattr(candidate.profile, "name", ""),
                final_score=getattr(candidate, "final_trade_score", getattr(candidate, "score", 0.0)),
                reasons=[classification.primary, classification.explanation, *list(classification.secondary or [])],
                candidate=candidate,
            )
            candidate.score_breakdown["setup_watch_state"] = watch.watch_state
            candidate.score_breakdown["setup_watch_priority"] = watch.priority
            candidate.score_breakdown["setup_watch_blocker"] = watch.blocker
            candidate.score_breakdown["setup_watch_next_action"] = watch.next_action
            candidate.score_breakdown["setup_watch_summary"] = watch.management_summary
        except Exception:
            pass

    def _resolve_strike_symbols(self, strike) -> tuple[bool, list[str]]:
        if not self.broker or not hasattr(self.broker, "resolver"):
            return False, ["Broker resolver unavailable; cannot validate tradingsymbol/instrument_token/lot_size"]
        try:
            result = self.broker.resolver.resolve_legs(strike.legs)
            if result.approved:
                strike.legs[:] = result.resolved_legs
                unresolved = [l.symbol_hint for l in strike.legs if not l.tradingsymbol or not l.instrument_token or not l.lot_size]
                if unresolved:
                    return False, ["Resolved legs still missing broker metadata: " + ", ".join(unresolved)]
            return result.approved, result.reasons
        except Exception as exc:
            return False, [f"Symbol resolution exception: {exc!r}"]

    def _lot_size(self, instrument: str, mode: TradingMode | None = None) -> int:
        """Resolve lot size dynamically from broker instrument master.

        Production/PAPER/LIVE execution must fail closed when broker metadata is
        unavailable.  Static config/default-1 fallback is allowed only when the
        user explicitly enables offline demo fallback, so scoring/strike selection
        cannot silently use a stale or wrong quantity.
        """
        try:
            master = getattr(self.broker, "instrument_master", None)
            if master is not None:
                if not getattr(master, "records", None):
                    try:
                        master.ensure_loaded()
                    except Exception:
                        master.load_from_cache()
                dynamic = master.resolve_lot_size(instrument, exchange=self.settings.get("broker.instrument_exchange", "NFO"))
                if dynamic and int(dynamic) > 0:
                    return int(dynamic)
        except Exception:
            pass

        allow_offline_fallback = bool(self.settings.get("execution.allow_offline_lot_size_fallback", False))
        mode_value = mode.value if hasattr(mode, "value") else str(mode or self.settings.get("app.mode", "PAPER"))
        if allow_offline_fallback and str(mode_value).upper() in {"SHADOW", "RESEARCH", "BACKTEST", "DEMO"}:
            configured = self.settings.get(f"instruments.lot_sizes.{instrument}")
            if configured and int(configured) > 0:
                return int(configured)
            return 1
        return 0
