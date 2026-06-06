from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Tuple

from optionedge_ai.contracts.models import to_flat_dict
from optionedge_ai.unified_truth.unified_time_truth import UnifiedTimeAuthority
from optionedge_ai.unified_truth.unified_schema_truth import UnifiedSchemaContractRegistry, SCHEMA_TRUTH_LAYER
from optionedge_ai.unified_truth.unified_identity_truth import UnifiedIdentityCorrelationAuthority
from optionedge_ai.unified_truth.unified_freshness_truth import UnifiedFreshnessLatencyAuthority
from optionedge_ai.unified_truth.unified_idempotency_truth import IDEMPOTENCY_TRUTH_LAYER, UnifiedIdempotencyDedupAuthority
from optionedge_ai.unified_truth.unified_transaction_truth import TRANSACTION_TRUTH_LAYER, UnifiedTransactionAtomicityAuthority
from optionedge_ai.unified_truth.unified_recovery_truth import RECOVERY_TRUTH_LAYER, UnifiedRecoveryRestartAuthority
from optionedge_ai.unified_truth.unified_model_feature_truth import MODEL_FEATURE_TRUTH_LAYER, UnifiedModelFeatureTruthAuthority
from optionedge_ai.unified_truth.unified_config_snapshot_truth import CONFIG_SNAPSHOT_TRUTH_LAYER, UnifiedConfigSnapshotAuthority
from optionedge_ai.unified_truth.unified_manual_override_truth import MANUAL_OVERRIDE_TRUTH_LAYER, UnifiedManualOverrideTruthAuthority


# v11.28.50: complete top-to-bottom unified truth framework.
# Any layer that contributes data to decision, dashboard, Excel/report, alerts or audit
# must publish one normalized truth row under the same truth_id.  The purpose is not
# to replace specialist engines; it is to stop every module from silently creating
# its own private version of the truth.
CRITICAL_LAYERS = {
    "TIME_CLOCK_TRUTH",
    "SCHEMA_CONTRACT_TRUTH",
    "IDENTITY_CORRELATION_TRUTH",
    "FRESHNESS_LATENCY_TRUTH",
    "IDEMPOTENCY_DEDUP_TRUTH",
    "TRANSACTION_ATOMICITY_TRUTH",
    "RECOVERY_RESTART_TRUTH",
    "MODEL_FEATURE_TRUTH",
    "CONFIG_SNAPSHOT_TRUTH",
    "MANUAL_OVERRIDE_TRUTH",
    "INSTRUMENT_MASTER_TRUTH",
    "MARKET_SESSION_TRUTH",
    "CANDLE_MTF_TRUTH",
    "MARKET_DATA_TRUTH",
    "OPTION_CHAIN_DATA_TRUTH",
    "STRATEGY_SIGNAL_TRUTH",
    "AI_PREDICTION_TRUTH",
    "DECISION_EXPLANATION_TRUTH",
    "RISK_CAPITAL_TRUTH",
    "BROKER_POSITION_TRUTH",
    "EXECUTION_LIFECYCLE_TRUTH",
    "PNL_TRUTH",
    "ALERT_EVENT_TRUTH",
    "REPORT_EXCEL_TRUTH",
    "CONFIG_RUNTIME_TRUTH",
    "AUDIT_REPLAY_TRUTH",
    "COMMON_DATA_QUALITY_GATE",
}

ALLOW_STATUSES = {
    "LIVE_FULL",
    "EVENT_LINKED",
    "PRE_ORDER_ATOMICITY_READY",
    "TRANSACTION_IN_PROGRESS",
    "RECOVERY_READY",
    "RECOVERY_NOT_REQUIRED",
    "MODEL_FEATURE_READY",
    "MODEL_NOT_APPLICABLE",
    "OBSERVED",
    "NO_ALERT_REQUIRED",
    "NO_OPEN_EXECUTION_PLAN",
    "OBSERVE_ONLY",
    "CONFIG_LOCKED",
    "CONFIG_SNAPSHOT_LOCKED",
    "REPLAY_READY",
    "SESSION_CLOSED_SAFE",
}


@dataclass(frozen=True)
class UnifiedTruthGateResult:
    approved: bool
    status: str
    action: str
    score: float
    reason: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    truth_id: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTruthHub:
    """Institution-grade source-of-truth normalizer for OptionEdge_AI.

    Contract:
    - Decision-making, dashboard, Excel/report, alerts and audit preserve the same truth_id.
    - Specialist engines remain owners of domain calculations, but their outputs are normalized here.
    - Missing/stale/partial critical data is visible and fail-closed before execution.
    - No fake, dummy or fallback-created market rows are produced by this hub.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.enabled = bool(self._get("unified_truth.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.fail_closed", True))
        self.min_score = float(self._get("unified_truth.min_score", 85.0))
        self.require_option_chain_for_options = bool(self._get("unified_truth.require_option_chain_for_options", True))
        self.require_data_truth_for_execution = bool(self._get("unified_truth.require_data_truth_for_execution", True))
        self.time_authority = UnifiedTimeAuthority(settings)
        self.schema_registry = UnifiedSchemaContractRegistry()
        self.identity_authority = UnifiedIdentityCorrelationAuthority()
        self.freshness_authority = UnifiedFreshnessLatencyAuthority(settings, time_authority=self.time_authority)
        self.idempotency_authority = UnifiedIdempotencyDedupAuthority()
        self.transaction_authority = UnifiedTransactionAtomicityAuthority(settings)
        self.recovery_authority = UnifiedRecoveryRestartAuthority(settings)
        self.model_feature_authority = UnifiedModelFeatureTruthAuthority(settings)
        self.config_snapshot_authority = UnifiedConfigSnapshotAuthority(settings)
        self.manual_override_authority = UnifiedManualOverrideTruthAuthority(settings)

    def publish_decision_truth(
        self,
        *,
        logs: Any,
        decision: Any,
        stage: str = "POST_DECISION",
        data_truth: Any = None,
        capital_decision: Any = None,
        broker_reconciliation: Any = None,
        alert_record: Any = None,
        execution_record: Any = None,
        mode: str = "",
    ) -> UnifiedTruthGateResult:
        if not self.enabled:
            return UnifiedTruthGateResult(True, "DISABLED", "ALLOW", 100.0, "Unified truth disabled by config")
        rows = self.build_truth_rows(
            decision=decision,
            stage=stage,
            data_truth=data_truth,
            capital_decision=capital_decision,
            broker_reconciliation=broker_reconciliation,
            alert_record=alert_record,
            execution_record=execution_record,
            mode=mode,
        )
        for category, row in rows:
            try:
                logs.log(category, row)
            except Exception:
                # The publisher is non-throwing so the trading loop is not broken by a disk/dashboard writer issue.
                pass
        summary = next((r for c, r in rows if c == "unified_data_truth"), {})
        return UnifiedTruthGateResult(
            approved=bool(summary.get("gate_approved", False)),
            status=str(summary.get("global_status", "UNKNOWN")),
            action=str(summary.get("gate_action", "WAIT")),
            score=float(summary.get("global_score", 0.0) or 0.0),
            reason=str(summary.get("gate_reason", "Unified truth unavailable")),
            reasons=self._split(summary.get("gate_reasons")),
            warnings=self._split(summary.get("gate_warnings")),
            truth_id=str(summary.get("truth_id", "")),
        )

    def build_truth_rows(
        self,
        *,
        decision: Any,
        stage: str,
        data_truth: Any = None,
        capital_decision: Any = None,
        broker_reconciliation: Any = None,
        alert_record: Any = None,
        execution_record: Any = None,
        mode: str = "",
    ) -> List[Tuple[str, Dict[str, Any]]]:
        time_snapshot = self.time_authority.snapshot(self._metadata(decision))
        ts = time_snapshot.timestamp_local
        ids = self._ids(decision)
        mode = mode or self._mode(decision)
        truth_id = self._truth_id(ids, stage, ts)
        base = {
            **ids,
            "truth_id": truth_id,
            "correlation_id": self.identity_authority.build_correlation_id("unified_decision_truth", {**ids, "truth_id": truth_id}),
            "timestamp": ts,
            "stage": stage,
            "mode": mode,
            "paper_live_scope": "PAPER_AND_LIVE_SAME_TRUTH_PIPELINE",
            "time_authority": time_snapshot.time_authority,
            "unified_timestamp_utc": time_snapshot.timestamp_utc,
            "unified_timestamp_local": time_snapshot.timestamp_local,
            "unified_epoch_ms": time_snapshot.epoch_ms,
            "exchange_timezone": time_snapshot.exchange_timezone,
            "business_date": time_snapshot.business_date,
            "market_session_state": time_snapshot.market_session_state,
        }

        layers = [
            self._time_clock_layer(base, decision),
            self._schema_contract_layer(base, decision),
            self._identity_correlation_layer(base, decision, alert_record=alert_record, execution_record=execution_record),
            self._freshness_latency_layer(base, decision),
            self._idempotency_dedup_layer(base, decision, execution_record=execution_record, alert_record=alert_record),
            self._transaction_atomicity_layer(base, decision, execution_record=execution_record),
            self._recovery_restart_layer(base, decision, broker_reconciliation=broker_reconciliation, execution_record=execution_record),
            self._instrument_layer(base, decision),
            self._session_layer(base, decision),
            self._candle_mtf_layer(base, decision),
            self._market_layer(base, decision),
            self._option_chain_layer(base, decision, data_truth),
            self._strategy_signal_layer(base, decision),
            self._ai_prediction_layer(base, decision),
            self._model_feature_layer(base, decision),
            self._config_snapshot_layer(base, decision, mode),
            self._manual_override_layer(base, decision),
            self._explanation_layer(base, decision),
            self._capital_layer(base, decision, capital_decision),
            self._broker_layer(base, decision, broker_reconciliation),
            self._execution_lifecycle_layer(base, decision, execution_record),
            self._pnl_layer(base, decision, broker_reconciliation, execution_record),
            self._alert_layer(base, decision, alert_record),
            self._report_layer(base, decision),
            self._config_runtime_layer(base, decision, mode),
            self._audit_replay_layer(base, decision),
            self._common_gate_layer(base, data_truth),
        ]
        gate = self._evaluate_layers(layers, decision=decision)
        summary = {
            **base,
            "global_status": gate.status,
            "global_score": gate.score,
            "gate_approved": gate.approved,
            "gate_action": gate.action,
            "gate_reason": gate.reason,
            "gate_reasons": self._join(gate.reasons),
            "gate_warnings": self._join(gate.warnings),
            "source_contract": "Decision, dashboard, Excel/report, alerts and audit must use this truth_id/source snapshot.",
            "centralized_data_contract": "No module should create a private decision/dashboard/report version of data that is already represented by a unified truth layer.",
            "no_fallback_policy": "No fallback-based silent decision; missing/stale/partial critical truth blocks or waits.",
            "dynamic_data_only": True,
            "fake_dummy_data": False,
            "unified_layers_required": self._join(sorted(CRITICAL_LAYERS)),
        }
        gate_row = {**gate.to_dict(), **base}
        gate_row["truth_id"] = truth_id
        rows: List[Tuple[str, Dict[str, Any]]] = [
            ("unified_data_truth", summary),
            ("unified_data_quality_gate", gate_row),
        ]
        cat_map = {
            "TIME_CLOCK_TRUTH": "unified_time_clock_truth",
            "SCHEMA_CONTRACT_TRUTH": "unified_schema_contract_truth",
            "IDENTITY_CORRELATION_TRUTH": "unified_identity_correlation_truth",
            "FRESHNESS_LATENCY_TRUTH": "unified_freshness_latency_truth",
            "IDEMPOTENCY_DEDUP_TRUTH": "unified_idempotency_dedup_truth",
            "TRANSACTION_ATOMICITY_TRUTH": "unified_transaction_atomicity_truth",
            "RECOVERY_RESTART_TRUTH": "unified_recovery_restart_truth",
            "MODEL_FEATURE_TRUTH": "unified_model_feature_truth",
            "CONFIG_SNAPSHOT_TRUTH": "unified_config_snapshot_truth",
            "MANUAL_OVERRIDE_TRUTH": "unified_manual_override_truth",
            "INSTRUMENT_MASTER_TRUTH": "unified_instrument_master_truth",
            "MARKET_SESSION_TRUTH": "unified_market_session_truth",
            "CANDLE_MTF_TRUTH": "unified_candle_mtf_truth",
            "MARKET_DATA_TRUTH": "unified_market_data_truth",
            "OPTION_CHAIN_DATA_TRUTH": "unified_option_chain_truth",
            "STRATEGY_SIGNAL_TRUTH": "unified_strategy_signal_truth",
            "AI_PREDICTION_TRUTH": "unified_ai_prediction_truth",
            "DECISION_EXPLANATION_TRUTH": "unified_decision_explanation_truth",
            "RISK_CAPITAL_TRUTH": "unified_capital_risk_truth",
            "BROKER_POSITION_TRUTH": "unified_position_broker_truth",
            "EXECUTION_LIFECYCLE_TRUTH": "unified_execution_lifecycle_truth",
            # Backward-compatible alias remains logged below for older dashboard references.
            "PNL_TRUTH": "unified_pnl_truth",
            "ALERT_EVENT_TRUTH": "unified_alert_event_truth",
            "REPORT_EXCEL_TRUTH": "unified_report_excel_truth",
            "CONFIG_RUNTIME_TRUTH": "unified_config_runtime_truth",
            "AUDIT_REPLAY_TRUTH": "unified_audit_replay_truth",
            "COMMON_DATA_QUALITY_GATE": "unified_common_data_quality_gate",
        }
        for layer in layers:
            rows.append(("unified_truth_layers", layer))
            rows.append((cat_map.get(layer["layer"], "unified_truth_layers"), layer))
            if layer["layer"] == "EXECUTION_LIFECYCLE_TRUTH":
                rows.append(("unified_trade_lifecycle_truth", layer))
        return rows

    # ----------------------------- domain layers -----------------------------

    def _schema_contract_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        layer = self.schema_registry.build_schema_layer(
            base,
            status="LIVE_FULL",
            reason="Unified schema contract is active; shared rows are canonicalized and version-stamped before central publish/read.",
        )
        return layer


    def _identity_correlation_layer(self, base: Dict[str, Any], decision: Any, alert_record: Any = None, execution_record: Any = None) -> Dict[str, Any]:
        record = {**base}
        record.update(self._flat(alert_record) if alert_record is not None else {})
        record.update({f"execution.{k}": v for k, v in self._flat(execution_record).items()} if execution_record is not None else {})
        identity = self.identity_authority.extract_identity("unified_decision_truth", record)
        result = self.identity_authority.evaluate("unified_decision_truth", {**record, **identity})
        status = result.identity_status
        score = result.identity_score
        action = "ALLOW" if status == "IDENTITY_LINKED" else "WAIT"
        return self._layer(base, "IDENTITY_CORRELATION_TRUTH", status, score, action, [result.identity_reason], {
            "correlation_id": result.correlation_id,
            "scan_id": identity.get("scan_id", ""),
            "signal_id": identity.get("signal_id", ""),
            "decision_id": identity.get("decision_id", base.get("decision_id", "")),
            "trade_id": identity.get("trade_id", base.get("trade_id", "")),
            "order_id": identity.get("order_id", ""),
            "broker_order_id": identity.get("broker_order_id", ""),
            "position_id": identity.get("position_id", ""),
            "alert_id": identity.get("alert_id", ""),
            "report_id": identity.get("report_id", ""),
            "snapshot_id": identity.get("snapshot_id", base.get("snapshot_id", "")),
            "market_snapshot_id": identity.get("market_snapshot_id", base.get("market_snapshot_id", "")),
            "option_chain_snapshot_id": identity.get("option_chain_snapshot_id", base.get("option_chain_snapshot_id", "")),
            "identity_fields_present": result.identity_fields_present,
            "identity_fields_missing": result.identity_fields_missing,
            "identity_chain": result.identity_chain,
            "contract": "scan_id/signal_id/decision_id/trade_id/order_id/broker_order_id/position_id/alert_id/report_id must remain traceable through one truth_id/correlation_id.",
        })

    def _time_clock_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        snap = self.time_authority.snapshot(metadata)
        status = "LIVE_FULL" if snap.action == "ALLOW" else "STALE"
        score = 100.0 if status == "LIVE_FULL" else 55.0
        return self._layer(base, "TIME_CLOCK_TRUTH", status, score, snap.action, [snap.reason], {
            "time_authority": snap.time_authority,
            "timestamp_utc": snap.timestamp_utc,
            "timestamp_local": snap.timestamp_local,
            "epoch_ms": snap.epoch_ms,
            "exchange_timezone": snap.exchange_timezone,
            "business_date": snap.business_date,
            "market_session_state": snap.market_session_state,
            "clock_drift_ms": snap.clock_drift_ms,
            "event_age_ms": snap.event_age_ms,
            "drift_status": snap.drift_status,
            "freshness_status": snap.freshness_status,
            "event_timestamp_source": snap.event_timestamp_source,
            "normalized_event_timestamp_utc": snap.normalized_event_timestamp_utc,
            "normalized_event_timestamp_local": snap.normalized_event_timestamp_local,
            "contract": "Every decision, candle, quote, order, alert, report and audit row must preserve Unified Time Authority timestamps.",
        })


    def _freshness_latency_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        return self.freshness_authority.build_layer(base, decision)

    def _idempotency_dedup_layer(self, base: Dict[str, Any], decision: Any, execution_record: Any = None, alert_record: Any = None) -> Dict[str, Any]:
        record = {**base}
        flat_execution = self._flat(execution_record) if execution_record is not None else {}
        record.update(flat_execution)
        record.update({f"alert.{k}": v for k, v in self._flat(alert_record).items()} if alert_record is not None else {})
        record.setdefault("instrument", base.get("instrument", getattr(decision, "instrument", "")))
        has_order_intent = any(record.get(k) for k in ("order_id", "broker_order_id", "execution_id")) or str(flat_execution.get("status", "")).upper() in {"ORDER_READY", "ORDER_PLACED", "BROKER_SUBMIT", "ROUTE_ORDER"}
        if not has_order_intent:
            # Pre-order truth scans can be run repeatedly while the engine is still deciding.
            # Repeated scans are not duplicate broker intents.  Actual order/execution rows
            # written through LogRouter still receive hard duplicate blocking.
            result = self.idempotency_authority.evaluate("unified_pre_order_readiness", {**record, "pre_order_readiness_only": True})
            status = "IDEMPOTENCY_UNIQUE"
            score = 100.0
            action = "ALLOW"
            reason = "Pre-order readiness scan only; no broker order/execution intent exists yet. Actual order routing remains protected by LogRouter idempotency."
        else:
            result = self.idempotency_authority.evaluate("unified_pre_order_execution", record)
            status = result.dedupe_status
            score = result.dedupe_score * 100.0
            action = "NO_TRADE" if status in {"DUPLICATE_INTENT_BLOCK_REQUIRED", "IDEMPOTENCY_KEY_MISSING"} else "ALLOW"
            reason = result.dedupe_reason
        return self._layer(base, "IDEMPOTENCY_DEDUP_TRUTH", status, score, action, [reason], {
            "idempotency_key": result.idempotency_key,
            "idempotency_scope": result.idempotency_scope,
            "dedupe_action": result.dedupe_action,
            "dedupe_seen_count": result.seen_count,
            "duplicate_count": result.duplicate_count,
            "dedupe_window_seconds": result.dedupe_window_seconds,
            "duplicate_guard_contract": result.duplicate_guard_contract,
            "order_submission_lock_contract": result.order_submission_lock_contract,
            "same_symbol_open_trade_guard": result.same_symbol_open_trade_guard,
        })


    def _transaction_atomicity_layer(self, base: Dict[str, Any], decision: Any, execution_record: Any = None) -> Dict[str, Any]:
        record = {**base}
        record.update(self._flat(execution_record) if execution_record is not None else {})
        record.setdefault("source_category", "unified_decision_truth")
        layer = self.transaction_authority.build_layer(base, execution_record=record)
        layer["contract"] = "Every side-effecting trade transaction must be auditable as decision frozen -> risk approved -> execution intent -> pre-order audit -> order sent -> broker response -> post-order audit -> dashboard/report update."
        return layer

    def _recovery_restart_layer(self, base: Dict[str, Any], decision: Any, broker_reconciliation: Any = None, execution_record: Any = None) -> Dict[str, Any]:
        layer = self.recovery_authority.build_layer(base, decision=decision, broker_reconciliation=broker_reconciliation, execution_record=execution_record)
        layer["contract"] = "Startup broker reconciliation, open trade recovery, pending order recovery, SL/target protection check, capital resync and last truth snapshot restore must be clean before new PAPER/LIVE execution."
        return layer

    def _instrument_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        plan = getattr(decision, "execution_plan", None)
        legs = self._sequence(getattr(plan, "legs", None)) if plan else []
        metadata = self._metadata(decision)
        instrument = base.get("instrument", "UNKNOWN")
        resolver = self._first(metadata.get("instrument_resolver"), metadata.get("symbol_resolver"), getattr(decision, "instrument_resolver", ""), default="CENTRAL_RESOLVER_EXPECTED")
        lot_sizes = [self._first(self._get_from_obj(l, "lot_size"), self._get_from_obj(l, "lot"), default="") for l in legs]
        tokens = [self._first(self._get_from_obj(l, "instrument_token"), self._get_from_obj(l, "token"), default="") for l in legs]
        trading_symbols = [self._first(self._get_from_obj(l, "tradingsymbol"), self._get_from_obj(l, "symbol"), default="") for l in legs]
        has_plan = bool(plan)
        missing = []
        if instrument in {"", "UNKNOWN", "NONE"}:
            missing.append("instrument")
        if has_plan and not any(tokens + trading_symbols):
            missing.append("tradingsymbol_or_token")
        status = "LIVE_FULL" if not missing else ("LIVE_PARTIAL" if not has_plan else "BLOCKED")
        score = 100.0 if status == "LIVE_FULL" else (75.0 if status == "LIVE_PARTIAL" else 0.0)
        action = "ALLOW" if score >= 85 else ("WAIT" if not has_plan else "NO_TRADE")
        return self._layer(base, "INSTRUMENT_MASTER_TRUTH", status, score, action, ["Instrument mapping normalized through central truth layer." if not missing else "Missing instrument master fields: " + self._join(missing)], {
            "instrument_resolver": resolver,
            "selected_symbol": instrument,
            "leg_count": len(legs),
            "tradingsymbols": self._join(trading_symbols),
            "instrument_tokens": self._join(tokens),
            "lot_sizes": self._join(lot_sizes),
            "expiry": self._first(metadata.get("expiry"), getattr(decision, "expiry", "")),
        })

    def _session_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        session = str(self._first(metadata.get("market_session"), metadata.get("session_status"), getattr(decision, "market_session", ""), default="UNKNOWN")).upper()
        is_closed = session in {"CLOSED", "MARKET_CLOSED", "SESSION_CLOSED"}
        is_unknown = session in {"", "UNKNOWN", "NONE"}
        if is_closed:
            status, score, action = "SESSION_CLOSED_SAFE", 100.0, "OBSERVE"
        elif is_unknown:
            status, score, action = "LIVE_PARTIAL", 80.0, "WAIT"
        else:
            status, score, action = "LIVE_FULL", 100.0, "ALLOW"
        return self._layer(base, "MARKET_SESSION_TRUTH", status, score, action, ["Market session truth normalized; execution must share the same session state as dashboard/report."], {
            "market_session": session,
            "expiry_day": self._first(metadata.get("expiry_day"), metadata.get("is_expiry_day"), default=""),
            "holiday_status": self._first(metadata.get("holiday_status"), default=""),
            "special_session": self._first(metadata.get("special_session"), default=""),
        })

    def _candle_mtf_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        chart = getattr(decision, "chart_snapshot", None)
        metadata = self._metadata(decision)
        tf_alignment = self._first(metadata.get("mtf_alignment"), metadata.get("mtf_status"), getattr(decision, "mtf_alignment", ""), default="UNKNOWN")
        candle_time = self._first(metadata.get("latest_candle_time"), metadata.get("candle_time"), getattr(decision, "latest_candle_time", ""), default="")
        direction = self._first(getattr(chart, "final_direction", "") if chart else "", getattr(decision, "direction", ""), default="")
        chart_score = self._first(getattr(chart, "chart_score", "") if chart else "", getattr(decision, "chart_score", ""), default="")
        status = "LIVE_FULL" if direction or chart_score or tf_alignment not in {"UNKNOWN", ""} else "LIVE_PARTIAL"
        score = 100.0 if status == "LIVE_FULL" else 75.0
        return self._layer(base, "CANDLE_MTF_TRUTH", status, score, "ALLOW" if score >= 85 else "WAIT", ["Candle/MTF truth normalized from the same chart snapshot used by decision explanation."], {
            "candle_source": self._first(metadata.get("candle_source"), metadata.get("source"), default="DECISION_CHART_SNAPSHOT"),
            "latest_candle_time": candle_time,
            "timeframes": self._first(metadata.get("timeframes"), metadata.get("mtf_timeframes"), default=""),
            "mtf_alignment": tf_alignment,
            "chart_direction": direction,
            "chart_score": chart_score,
            "missing_candle_policy": self._first(metadata.get("missing_candle_policy"), default="WAIT_NO_TRADE_ON_STALE_OR_MISSING"),
        })

    def _market_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        prediction = metadata.get("market_prediction", {}) if isinstance(metadata.get("market_prediction", {}), dict) else {}
        spot = self._first(prediction.get("spot"), prediction.get("spot_price"), prediction.get("underlying_price"), metadata.get("spot"), metadata.get("spot_price"), getattr(decision, "spot_price", None))
        source = self._first(getattr(decision, "data_source", ""), metadata.get("source"), prediction.get("source"), default="DECISION_PIPELINE")
        status, score, action = ("LIVE_FULL", 100.0, "ALLOW") if self._positive_num(spot) else ("LIVE_PARTIAL", 70.0, "WAIT")
        reason = "Market data truth normalized from decision pipeline." if score >= 85 else "Spot/index price was not exposed in normalized decision metadata; verify live market snapshot bridge."
        chart = getattr(decision, "chart_snapshot", None)
        return self._layer(base, "MARKET_DATA_TRUTH", status, score, action, [reason], {
            "spot_price": spot or "",
            "chart_direction": getattr(chart, "final_direction", "") if chart else "",
            "chart_score": getattr(chart, "chart_score", "") if chart else "",
            "volume_score": self._first(metadata.get("volume_score"), prediction.get("volume_score"), default=""),
            "vwap_status": self._first(metadata.get("vwap_status"), prediction.get("vwap_status"), default=""),
            "source": source,
        })

    def _option_chain_layer(self, base: Dict[str, Any], decision: Any, data_truth: Any = None) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        chain_truth = metadata.get("unified_option_chain_data_truth", {}) if isinstance(metadata.get("unified_option_chain_data_truth", {}), dict) else {}
        data_diag = getattr(data_truth, "diagnostics", {}) if data_truth is not None else {}
        data_diag = data_diag if isinstance(data_diag, dict) else {}
        option_status = self._first(chain_truth.get("data_status"), metadata.get("option_chain_data_status"), data_diag.get("option_chain_status"), default="UNKNOWN")
        rows = self._num(self._first(chain_truth.get("observed_strike_rows"), chain_truth.get("rows"), data_diag.get("observed_strike_rows"), default=0))
        has_execution_plan = bool(getattr(decision, "execution_plan", None))
        reasons: List[str] = []
        upper_status = str(option_status).upper()
        if upper_status == "LIVE_FULL":
            status, score = "LIVE_FULL", 100.0
        elif upper_status in {"NO_CHAIN_DATA", "UNKNOWN", ""}:
            status = "NO_CHAIN_DATA"
            score = 0.0 if has_execution_plan and self.require_option_chain_for_options else 55.0
            reasons.append("Unified live option-chain truth is not available for this decision snapshot.")
        else:
            status, score = "LIVE_PARTIAL", 65.0
            reasons.append(f"Unified option-chain data is {option_status}; dashboard/report can show it, but execution must wait unless safety tolerance explicitly approves it.")
        if rows and rows < float(self._get("options_intelligence.min_rows_for_full_view", 9)):
            status = "LIVE_PARTIAL" if status != "NO_CHAIN_DATA" else status
            score = min(score, 70.0)
            reasons.append(f"Observed strike rows {int(rows)} below full ladder threshold.")
        diag = {
            **chain_truth,
            "option_chain_status": option_status,
            "observed_strike_rows": rows,
            "pcr": self._first(chain_truth.get("pcr"), data_diag.get("pcr"), default=""),
            "max_pain": self._first(chain_truth.get("max_pain"), data_diag.get("max_pain"), default=""),
            "atm_iv": self._first(chain_truth.get("atm_iv"), data_diag.get("atm_iv"), default=""),
            "iv_percentile": self._first(chain_truth.get("iv_percentile"), data_diag.get("iv_percentile"), default=""),
            "source": self._first(chain_truth.get("source"), metadata.get("option_chain_source"), default="UNIFIED_OPTION_CHAIN_DATA_TRUTH"),
        }
        return self._layer(base, "OPTION_CHAIN_DATA_TRUTH", status, score, "ALLOW" if score >= 85 else ("NO_TRADE" if has_execution_plan and self.require_option_chain_for_options else "WAIT"), reasons or ["Unified option-chain truth available."], diag)

    def _strategy_signal_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        strategy = self._first(getattr(decision, "selected_strategy", ""), metadata.get("selected_strategy"), metadata.get("strategy"), default="")
        signal = self._first(getattr(decision, "signal", ""), metadata.get("signal"), metadata.get("pattern_signal"), default="")
        confidence = self._first(getattr(decision, "final_score", ""), metadata.get("confidence"), metadata.get("signal_confidence"), default="")
        status = "LIVE_FULL" if strategy or signal or confidence not in {"", None} else "LIVE_PARTIAL"
        score = 100.0 if status == "LIVE_FULL" else 75.0
        return self._layer(base, "STRATEGY_SIGNAL_TRUTH", status, score, "ALLOW" if score >= 85 else "WAIT", ["Strategy signal truth normalized so dashboard/report/audit show the same strategy context used by decision."], {
            "strategy": strategy,
            "signal": signal,
            "timeframe": self._first(metadata.get("timeframe"), metadata.get("signal_timeframe"), default=""),
            "pattern": self._first(metadata.get("pattern"), metadata.get("chart_pattern"), default=""),
            "confidence": confidence,
            "invalidation_reason": self._first(getattr(decision, "primary_reject_reason", ""), metadata.get("invalidation_reason"), default=""),
            "selected_option_legs": self._first(metadata.get("selected_option_legs"), default=""),
        })

    def _ai_prediction_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        prediction = metadata.get("market_prediction", {}) if isinstance(metadata.get("market_prediction", {}), dict) else {}
        score_val = self._first(prediction.get("score"), prediction.get("confidence"), metadata.get("prediction_confidence"), getattr(decision, "prediction_confidence", ""), default="")
        direction = self._first(prediction.get("direction"), prediction.get("bias"), metadata.get("prediction_direction"), getattr(decision, "prediction_direction", ""), default="")
        status = "LIVE_FULL" if direction or score_val not in {"", None} else "LIVE_PARTIAL"
        score = 100.0 if status == "LIVE_FULL" else 75.0
        return self._layer(base, "AI_PREDICTION_TRUTH", status, score, "ALLOW" if score >= 85 else "WAIT", ["AI/prediction truth normalized; prediction may support or warn but cannot bypass core gates."], {
            "prediction_direction": direction,
            "prediction_score": score_val,
            "model_version": self._first(prediction.get("model_version"), metadata.get("model_version"), default=""),
            "feature_snapshot_id": self._first(prediction.get("feature_snapshot_id"), metadata.get("feature_snapshot_id"), default=""),
            "prediction_reason": self._first(prediction.get("reason"), metadata.get("prediction_reason"), default=""),
            "input_quality": self._first(prediction.get("input_quality"), metadata.get("prediction_input_quality"), default=""),
        })

    def _model_feature_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        return self.model_feature_authority.build_layer(base, decision)

    def _broker_layer(self, base: Dict[str, Any], decision: Any, broker_reconciliation: Any = None) -> Dict[str, Any]:
        payload = self._flat(broker_reconciliation)
        status = str(self._first(payload.get("status"), payload.get("broker_status"), default="UNVERIFIED")).upper()
        approved = self._truthy(self._first(payload.get("approved"), payload.get("reconciled"), default=False))
        if approved or status in {"OK", "PASS", "RECONCILED", "LIVE_FULL"}:
            status, score = "LIVE_FULL", 100.0
        elif not getattr(decision, "execution_plan", None):
            status, score = "OBSERVE_ONLY", 80.0
        else:
            status, score = "UNVERIFIED", 70.0
        return self._layer(base, "BROKER_POSITION_TRUTH", status, score, "ALLOW" if score >= 85 else "WAIT", [self._first(payload.get("reason"), payload.get("message"), default="Broker/position truth normalized; final execution must verify broker truth before order placement.")], payload)

    def _capital_layer(self, base: Dict[str, Any], decision: Any, capital_decision: Any = None) -> Dict[str, Any]:
        risk = getattr(decision, "risk_snapshot", None)
        payload = self._flat(capital_decision) if capital_decision is not None else {}
        approved = self._first(payload.get("approved"), payload.get("status"), getattr(risk, "approved", None), default=True)
        approved_bool = self._truthy(approved)
        status = "LIVE_FULL" if approved_bool else "BLOCKED"
        score = 100.0 if approved_bool else 0.0
        diag = {**payload, "available_capital": self._first(payload.get("available_capital"), getattr(risk, "capital_available", "")), "capital_used": self._first(payload.get("capital_used"), getattr(risk, "capital_used", "")), "portfolio_heat": self._first(payload.get("portfolio_heat"), getattr(risk, "portfolio_heat", "")), "daily_pnl": getattr(risk, "daily_pnl", "") if risk else ""}
        return self._layer(base, "RISK_CAPITAL_TRUTH", status, score, "ALLOW" if approved_bool else "NO_TRADE", [self._first(payload.get("reason"), payload.get("reason_message"), self._join(getattr(risk, "reasons", []) or []), default="Capital/risk truth normalized from unified capital gate or risk snapshot.")], diag)

    def _execution_lifecycle_layer(self, base: Dict[str, Any], decision: Any, execution_record: Any = None) -> Dict[str, Any]:
        plan = getattr(decision, "execution_plan", None)
        payload = self._flat(execution_record) if execution_record is not None else {}
        if plan:
            status, score, action = "APPROVED_PENDING_EXECUTION_GATE", 85.0, "WAIT_FOR_EXECUTION_GATES"
            reason = "Decision has execution plan; order placement must continue through symbol, lot, data-truth, capital, broker, protection and governance gates."
        else:
            status, score, action = "NO_OPEN_EXECUTION_PLAN", 100.0, "OBSERVE"
            reason = "No execution plan produced for this scan."
        return self._layer(base, "EXECUTION_LIFECYCLE_TRUTH", status, score, action, [reason], {**payload, "selected_strategy": getattr(decision, "selected_strategy", ""), "decision_status": getattr(getattr(decision, "status", None), "value", getattr(decision, "status", "")), "protection_status": self._first(payload.get("protection_status"), default="")})

    def _pnl_layer(self, base: Dict[str, Any], decision: Any, broker_reconciliation: Any = None, execution_record: Any = None) -> Dict[str, Any]:
        broker_payload = self._flat(broker_reconciliation)
        exec_payload = self._flat(execution_record)
        risk = getattr(decision, "risk_snapshot", None)
        pnl = self._first(broker_payload.get("net_pnl"), exec_payload.get("net_pnl"), getattr(risk, "daily_pnl", ""), default="")
        reliability = self._first(broker_payload.get("pnl_reliability"), exec_payload.get("pnl_reliability"), default="UNVERIFIED" if getattr(decision, "execution_plan", None) else "OBSERVE_ONLY")
        status = "LIVE_FULL" if str(reliability).upper() in {"LIVE_FULL", "BROKER_VERIFIED", "OK", "PASS"} else ("OBSERVE_ONLY" if not getattr(decision, "execution_plan", None) else "LIVE_PARTIAL")
        score = 100.0 if status == "LIVE_FULL" else (80.0 if status == "OBSERVE_ONLY" else 70.0)
        return self._layer(base, "PNL_TRUTH", status, score, "ALLOW" if score >= 85 else "WAIT", ["P&L truth normalized so dashboard, risk, Excel and alerts do not calculate conflicting P&L."], {
            "net_pnl": pnl,
            "realized_pnl": self._first(broker_payload.get("realized_pnl"), exec_payload.get("realized_pnl"), default=""),
            "unrealized_pnl": self._first(broker_payload.get("unrealized_pnl"), exec_payload.get("unrealized_pnl"), default=""),
            "mtm_source": self._first(broker_payload.get("mtm_source"), exec_payload.get("price_source"), default=""),
            "pnl_reliability": reliability,
        })

    def _manual_override_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = self._metadata(decision)
        override_record = metadata.get("manual_override") or metadata.get("mobile_confirmation") or metadata.get("user_confirmation") or metadata.get("manual_command") or None
        layer = self.manual_override_authority.build_manual_override_layer(base, decision=decision, override_record=override_record)
        layer["contract"] = "Manual approve/reject, mobile confirmation, kill-switch toggle and PAPER/LIVE mode changes are preserved under the same truth_id and cannot bypass unified hard-enforcement gates."
        return layer

    def _explanation_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        reasons = list(getattr(decision, "reasons", []) or [])
        primary = self._first(getattr(decision, "primary_reject_reason", ""), getattr(decision, "human_explanation", ""), reasons[0] if reasons else "", default="Decision explanation pending.")
        status = "LIVE_FULL" if primary or reasons else "LIVE_PARTIAL"
        return self._layer(base, "DECISION_EXPLANATION_TRUTH", status, 100.0 if status == "LIVE_FULL" else 70.0, "ALLOW" if status == "LIVE_FULL" else "WAIT", [primary], {
            "primary_reject_reason": getattr(decision, "primary_reject_reason", ""),
            "secondary_reject_reasons": self._join(getattr(decision, "secondary_reject_reasons", []) or []),
            "rejection_stage": getattr(decision, "rejection_stage", ""),
            "human_explanation": getattr(decision, "human_explanation", ""),
            "reasons": self._join(reasons),
            "final_score": getattr(decision, "final_score", ""),
        })

    def _alert_layer(self, base: Dict[str, Any], decision: Any, alert_record: Any = None) -> Dict[str, Any]:
        payload = self._flat(alert_record) if alert_record is not None else {}
        status = "EVENT_LINKED" if payload else "NO_ALERT_REQUIRED"
        return self._layer(base, "ALERT_EVENT_TRUTH", status, 100.0, "ALLOW", ["Alerts must carry decision_id/truth_id/trade_id when emitted."], payload)

    def _report_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        return self._layer(base, "REPORT_EXCEL_TRUTH", "LIVE_FULL", 100.0, "ALLOW", ["Dashboard and Excel consume unified_data_truth and unified_* layer logs for this truth_id."], {
            "excel_sheets": "Unified Data Truth; Unified Truth Layers; Unified Time Clock; Unified Instrument Master; Unified Session; Unified Candle MTF; Unified Market Data; Unified Option Chain; Unified Strategy Signal; Unified AI Prediction; Unified Broker Position; Unified Capital Risk; Unified Execution Lifecycle; Unified PnL; Unified Alerts; Unified Config Runtime; Unified Config Snapshot; Unified Audit Replay",
            "selected_symbol_scope": base.get("instrument", ""),
        })

    def _config_snapshot_layer(self, base: Dict[str, Any], decision: Any, mode: str) -> Dict[str, Any]:
        return self.config_snapshot_authority.build_config_layer(base, decision=decision, mode=mode)

    def _config_runtime_layer(self, base: Dict[str, Any], decision: Any, mode: str) -> Dict[str, Any]:
        return self._layer(base, "CONFIG_RUNTIME_TRUTH", "CONFIG_LOCKED", 100.0, "ALLOW", ["Runtime config/mode truth normalized; dashboard must display the same mode/risk settings that execution uses."], {
            "mode": mode,
            "paper_live_scope": base.get("paper_live_scope"),
            "fail_closed": self.fail_closed,
            "min_score": self.min_score,
            "require_option_chain_for_options": self.require_option_chain_for_options,
            "require_data_truth_for_execution": self.require_data_truth_for_execution,
            "time_authority": self.time_authority.authority_name,
            "exchange_timezone": self.time_authority.exchange_timezone,
            "max_clock_drift_ms": self.time_authority.max_clock_drift_ms,
            "max_event_age_seconds": self.time_authority.max_event_age_seconds,
            "max_quote_age_ms": self.freshness_authority.thresholds.get("quote"),
            "max_candle_age_ms": self.freshness_authority.thresholds.get("candle"),
            "max_option_chain_age_ms": self.freshness_authority.thresholds.get("option_chain"),
            "max_broker_position_age_ms": self.freshness_authority.thresholds.get("broker_position"),
            "max_capital_snapshot_age_ms": self.freshness_authority.thresholds.get("capital"),
            "max_order_status_age_ms": self.freshness_authority.thresholds.get("order_status"),
            "config_snapshot_contract": "Decision-impacting runtime config is frozen separately under CONFIG_SNAPSHOT_TRUTH.",
        })

    def _audit_replay_layer(self, base: Dict[str, Any], decision: Any) -> Dict[str, Any]:
        return self._layer(base, "AUDIT_REPLAY_TRUTH", "REPLAY_READY", 100.0, "ALLOW", ["Audit/replay truth links market snapshot, option-chain snapshot, decision, gates, alerts and report rows under one truth_id."], {
            "decision_id": base.get("decision_id"),
            "market_snapshot_id": base.get("market_snapshot_id"),
            "option_chain_snapshot_id": base.get("option_chain_snapshot_id"),
            "snapshot_id": base.get("snapshot_id"),
            "schema_version": base.get("schema_version"),
            "time_authority": base.get("time_authority"),
            "unified_timestamp_utc": base.get("unified_timestamp_utc"),
            "unified_timestamp_local": base.get("unified_timestamp_local"),
            "business_date": base.get("business_date"),
        })

    def _common_gate_layer(self, base: Dict[str, Any], data_truth: Any = None) -> Dict[str, Any]:
        if data_truth is None:
            return self._layer(base, "COMMON_DATA_QUALITY_GATE", "PENDING", 75.0, "WAIT", ["Specialized data-truth result not attached at this stage; final execution must evaluate MarketDataTruthEngine."], {})
        payload = self._flat(data_truth)
        approved = bool(getattr(data_truth, "approved", False) if hasattr(data_truth, "approved") else self._truthy(payload.get("approved")))
        score = float(self._first(getattr(data_truth, "data_truth_score", None), payload.get("data_truth_score"), default=0.0) or 0.0)
        status = "LIVE_FULL" if approved else "BLOCKED"
        return self._layer(base, "COMMON_DATA_QUALITY_GATE", status, score, "ALLOW" if approved else "NO_TRADE", [self._first(getattr(data_truth, "reason", ""), payload.get("reason"), default="Data quality gate normalized.")], payload)

    # ----------------------------- evaluation -----------------------------
    def _evaluate_layers(self, layers: List[Dict[str, Any]], *, decision: Any) -> UnifiedTruthGateResult:
        block: List[str] = []
        warnings: List[str] = []
        scores = [float(l.get("score", 0) or 0) for l in layers]
        has_plan = bool(getattr(decision, "execution_plan", None))
        for layer in layers:
            name = str(layer.get("layer"))
            status = str(layer.get("status", "")).upper()
            action = str(layer.get("action", "")).upper()
            if action == "NO_TRADE" or status in {"BLOCKED", "BROKER_DESYNC", "NO_CHAIN_DATA"}:
                block.append(f"{name}:{layer.get('reason','BLOCKED')}")
            elif status not in ALLOW_STATUSES:
                warnings.append(f"{name}:{status}:{layer.get('reason','')}")
        score = round(min(scores) if scores else 0.0, 2)
        if score < self.min_score:
            warnings.append(f"UNIFIED_TRUTH_SCORE_BELOW_MIN:{score}<{self.min_score}")
        if has_plan and self.fail_closed and warnings and not block:
            block.append("Execution plan present but one or more unified truth layers are not fully approved; fail-closed policy requires WAIT/NO_TRADE.")
        approved = not block
        action = "ALLOW" if approved else "NO_TRADE"
        status = "APPROVED" if approved else "BLOCKED"
        reason = "Unified truth approved" if approved else block[0]
        return UnifiedTruthGateResult(approved, status, action, score, reason, block, warnings)

    def _layer(self, base: Dict[str, Any], layer: str, status: str, score: float, action: str, reasons: List[str], diagnostics: Dict[str, Any]) -> Dict[str, Any]:
        reason = reasons[0] if reasons else status
        return {
            **base,
            "layer": layer,
            "status": status,
            "approved": action != "NO_TRADE" and status not in {"BLOCKED", "BROKER_DESYNC", "NO_CHAIN_DATA"},
            "score": round(float(score or 0.0), 2),
            "action": action,
            "reason": reason,
            "reasons": self._join(reasons),
            "centralized_truth": True,
            "no_private_module_data": True,
            **{f"diagnostics.{k}": v for k, v in (diagnostics or {}).items() if k not in base},
        }

    def should_block_execution(self, result: UnifiedTruthGateResult) -> bool:
        return self.enabled and self.fail_closed and not result.approved

    # ----------------------------- helpers -----------------------------
    def _ids(self, decision: Any) -> Dict[str, str]:
        plan = getattr(decision, "execution_plan", None)
        metadata = self._metadata(decision)
        return {
            "schema_version": str(getattr(decision, "schema_version", "")),
            "scan_id": str(self._first(metadata.get("scan_id"), getattr(decision, "scan_id", ""), default="")),
            "decision_id": str(getattr(decision, "decision_id", "NO_DECISION")),
            "signal_id": str(self._first(metadata.get("signal_id"), getattr(decision, "signal_id", ""), default="")),
            "trade_id": str(getattr(decision, "trade_id", "NO_TRADE")),
            "order_id": str(self._first(getattr(plan, "order_id", "") if plan else "", metadata.get("order_id"), default="")),
            "broker_order_id": str(self._first(getattr(plan, "broker_order_id", "") if plan else "", metadata.get("broker_order_id"), default="")),
            "position_id": str(self._first(metadata.get("position_id"), getattr(decision, "position_id", ""), default="")),
            "alert_id": str(self._first(metadata.get("alert_id"), getattr(decision, "alert_id", ""), default="")),
            "report_id": str(self._first(metadata.get("report_id"), getattr(decision, "report_id", ""), default="")),
            "snapshot_id": str(getattr(decision, "market_snapshot_id", "NO_SNAPSHOT")),
            "market_snapshot_id": str(getattr(decision, "market_snapshot_id", "")),
            "option_chain_snapshot_id": str(getattr(decision, "option_chain_snapshot_id", "")),
            "instrument": str(getattr(decision, "instrument", "UNKNOWN")).upper(),
        }

    def _truth_id(self, ids: Dict[str, str], stage: str, ts: str) -> str:
        raw = json.dumps({"ids": ids, "stage": stage, "timestamp": ts}, sort_keys=True, default=str)
        return "UTH-" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]

    def _mode(self, decision: Any) -> str:
        plan = getattr(decision, "execution_plan", None)
        mode = getattr(plan, "mode", "") if plan else ""
        return str(getattr(mode, "value", mode) or "PAPER_OR_LIVE_CONTEXT")

    def _metadata(self, decision: Any) -> Dict[str, Any]:
        chart = getattr(decision, "chart_snapshot", None)
        md = getattr(chart, "metadata", {}) if chart else {}
        return md if isinstance(md, dict) else {}

    @staticmethod
    def _flat(obj: Any) -> Dict[str, Any]:
        if obj is None:
            return {}
        if isinstance(obj, dict):
            return obj
        try:
            return to_flat_dict(obj)
        except Exception:
            return {"value": str(obj)}

    @staticmethod
    def _sequence(value: Any) -> List[Any]:
        if value is None:
            return []
        if isinstance(value, list):
            return value
        if isinstance(value, tuple):
            return list(value)
        return [value]

    @staticmethod
    def _get_from_obj(obj: Any, key: str) -> Any:
        if isinstance(obj, dict):
            return obj.get(key)
        return getattr(obj, key, None)

    @staticmethod
    def _first(*values: Any, default: Any = "") -> Any:
        for value in values:
            if value not in (None, "", "None", "null", "—"):
                return value
        return default

    @staticmethod
    def _num(value: Any) -> float:
        try:
            return float(value or 0.0)
        except Exception:
            return 0.0

    @classmethod
    def _positive_num(cls, value: Any) -> bool:
        return cls._num(value) > 0

    @staticmethod
    def _join(values: Iterable[Any]) -> str:
        if values is None:
            return ""
        if isinstance(values, str):
            return values
        return "; ".join(str(v) for v in values if v not in (None, ""))

    @staticmethod
    def _split(value: Any) -> List[str]:
        if not value:
            return []
        if isinstance(value, list):
            return [str(v) for v in value]
        return [v.strip() for v in str(value).split(";") if v.strip()]

    @staticmethod
    def _truthy(value: Any) -> bool:
        if isinstance(value, bool):
            return value
        return str(value).strip().upper() in {"1", "TRUE", "YES", "Y", "APPROVED", "PASS", "ALLOW", "OK", "LIVE_FULL", "RECONCILED"}

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
