from __future__ import annotations

import hashlib
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Tuple

from optionedge_ai.contracts.models import SCHEMA_VERSION

# v11.28.52: Central Publish Mode.
# This is the second step after read-only audit.  Specialist modules may still
# calculate their domain values, but every shared record written through the
# standard LogRouter is stamped with one normalized truth contract and mirrored
# into central publish categories.  It does not change decision/execution flow;
# it makes the publish path centralized and auditable.

LAYER_BY_CATEGORY: Mapping[str, str] = {
    "unified_time_clock_truth": "TIME_CLOCK_TRUTH",
    "unified_published_time_clock_truth": "TIME_CLOCK_TRUTH",
    "unified_schema_contract_truth": "SCHEMA_CONTRACT_TRUTH",
    "unified_schema_contract_status": "SCHEMA_CONTRACT_TRUTH",
    "unified_schema_contract_violations": "SCHEMA_CONTRACT_TRUTH",
    "unified_identity_correlation_truth": "IDENTITY_CORRELATION_TRUTH",
    "unified_identity_correlation_status": "IDENTITY_CORRELATION_TRUTH",
    "unified_identity_correlation_violations": "IDENTITY_CORRELATION_TRUTH",
    "unified_freshness_latency_truth": "FRESHNESS_LATENCY_TRUTH",
    "unified_freshness_latency_status": "FRESHNESS_LATENCY_TRUTH",
    "unified_freshness_latency_violations": "FRESHNESS_LATENCY_TRUTH",
    "unified_published_freshness_latency_truth": "FRESHNESS_LATENCY_TRUTH",
    "unified_idempotency_dedup_truth": "IDEMPOTENCY_DEDUP_TRUTH",
    "unified_transaction_atomicity_truth": "TRANSACTION_ATOMICITY_TRUTH",
    "unified_transaction_atomicity_status": "TRANSACTION_ATOMICITY_TRUTH",
    "unified_transaction_atomicity_violations": "TRANSACTION_ATOMICITY_TRUTH",
    "unified_published_transaction_atomicity_truth": "TRANSACTION_ATOMICITY_TRUTH",
    "unified_model_feature_truth": "MODEL_FEATURE_TRUTH",
    "unified_model_feature_status": "MODEL_FEATURE_TRUTH",
    "unified_model_feature_violations": "MODEL_FEATURE_TRUTH",
    "unified_published_model_feature_truth": "MODEL_FEATURE_TRUTH",
    "unified_config_snapshot_truth": "CONFIG_SNAPSHOT_TRUTH",
    "unified_config_snapshot_status": "CONFIG_SNAPSHOT_TRUTH",
    "unified_config_snapshot_violations": "CONFIG_SNAPSHOT_TRUTH",
    "unified_published_config_snapshot_truth": "CONFIG_SNAPSHOT_TRUTH",
    "unified_manual_override_truth": "MANUAL_OVERRIDE_TRUTH",
    "unified_manual_override_status": "MANUAL_OVERRIDE_TRUTH",
    "unified_manual_override_violations": "MANUAL_OVERRIDE_TRUTH",
    "unified_published_manual_override_truth": "MANUAL_OVERRIDE_TRUTH",
    "unified_recovery_restart_truth": "RECOVERY_RESTART_TRUTH",
    "unified_recovery_restart_status": "RECOVERY_RESTART_TRUTH",
    "unified_recovery_restart_violations": "RECOVERY_RESTART_TRUTH",
    "unified_published_recovery_restart_truth": "RECOVERY_RESTART_TRUTH",
    "unified_idempotency_dedup_status": "IDEMPOTENCY_DEDUP_TRUTH",
    "unified_idempotency_dedup_violations": "IDEMPOTENCY_DEDUP_TRUTH",
    "unified_published_idempotency_dedup_truth": "IDEMPOTENCY_DEDUP_TRUTH",
    "unified_published_transaction_atomicity_truth": "TRANSACTION_ATOMICITY_TRUTH",
    "unified_published_identity_correlation_truth": "IDENTITY_CORRELATION_TRUTH",
    "unified_published_schema_contract_truth": "SCHEMA_CONTRACT_TRUTH",
    "instrument_master_freshness": "INSTRUMENT_MASTER_TRUTH",
    "symbol_resolution": "INSTRUMENT_MASTER_TRUTH",
    "market_session": "MARKET_SESSION_TRUTH",
    "candles": "CANDLE_MTF_TRUTH",
    "chart_intelligence": "CANDLE_MTF_TRUTH",
    "chart_events": "CANDLE_MTF_TRUTH",
    "market_data": "MARKET_DATA_TRUTH",
    "data_truth": "MARKET_DATA_TRUTH",
    "data_truth_legs": "MARKET_DATA_TRUTH",
    "option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "option_chain_snapshot": "OPTION_CHAIN_DATA_TRUTH",
    "option_chain_ticks": "OPTION_CHAIN_DATA_TRUTH",
    "option_quotes": "OPTION_CHAIN_DATA_TRUTH",
    "live_option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "kite_option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "broker_option_chain": "OPTION_CHAIN_DATA_TRUTH",
    "kite_quotes": "OPTION_CHAIN_DATA_TRUTH",
    "option_quote_snapshot": "OPTION_CHAIN_DATA_TRUTH",
    "live_option_chain_summary": "OPTION_CHAIN_DATA_TRUTH",
    "strike_selection": "OPTION_CHAIN_DATA_TRUTH",
    "volatility_intelligence": "OPTION_CHAIN_DATA_TRUTH",
    "volatility_surface": "OPTION_CHAIN_DATA_TRUTH",
    "volatility_skew": "OPTION_CHAIN_DATA_TRUTH",
    "volatility_term_structure": "OPTION_CHAIN_DATA_TRUTH",
    "trade_candidates": "STRATEGY_SIGNAL_TRUTH",
    "decisions": "DECISION_EXPLANATION_TRUTH",
    "decision_summary": "DECISION_EXPLANATION_TRUTH",
    "decision_intelligence": "DECISION_EXPLANATION_TRUTH",
    "risk_reward": "DECISION_EXPLANATION_TRUTH",
    "market_prediction": "AI_PREDICTION_TRUTH",
    "ai_features": "MODEL_FEATURE_TRUTH",
    "model_features": "MODEL_FEATURE_TRUTH",
    "model_inference": "MODEL_FEATURE_TRUTH",
    "model_feature_truth": "MODEL_FEATURE_TRUTH",
    "prediction_risk": "AI_PREDICTION_TRUTH",
    "ai_shadow": "AI_PREDICTION_TRUTH",
    "ai_feature_store": "AI_PREDICTION_TRUTH",
    "risk": "RISK_CAPITAL_TRUTH",
    "portfolio_risk": "RISK_CAPITAL_TRUTH",
    "portfolio_exposure": "RISK_CAPITAL_TRUTH",
    "portfolio_stress": "RISK_CAPITAL_TRUTH",
    "capital_events": "RISK_CAPITAL_TRUTH",
    "broker_reconciliation": "BROKER_POSITION_TRUTH",
    "broker_reconciliation_hard_gate": "BROKER_POSITION_TRUTH",
    "broker_truth": "BROKER_POSITION_TRUTH",
    "position_reconciliation_repair": "BROKER_POSITION_TRUTH",
    "position_supervisor": "BROKER_POSITION_TRUTH",
    "executions": "EXECUTION_LIFECYCLE_TRUTH",
    "execution_quality": "EXECUTION_LIFECYCLE_TRUTH",
    "position_lifecycle": "EXECUTION_LIFECYCLE_TRUTH",
    "duplicate_trade_guard": "EXECUTION_LIFECYCLE_TRUTH",
    "partial_exit": "EXECUTION_LIFECYCLE_TRUTH",
    "exit_orders": "EXECUTION_LIFECYCLE_TRUTH",
    "trades": "EXECUTION_LIFECYCLE_TRUTH",
    "pnl": "PNL_TRUTH",
    "daily_pnl": "PNL_TRUTH",
    "alerts": "ALERT_EVENT_TRUTH",
    "telegram_delivery": "ALERT_EVENT_TRUTH",
    "notification_diagnostics": "ALERT_EVENT_TRUTH",
    "dashboard_export": "REPORT_EXCEL_TRUTH",
    "excel_export": "REPORT_EXCEL_TRUTH",
    "config_snapshot": "CONFIG_SNAPSHOT_TRUTH",
    "runtime_config_snapshot": "CONFIG_SNAPSHOT_TRUTH",
    "config_validation": "CONFIG_RUNTIME_TRUTH",
    "live_readiness": "CONFIG_RUNTIME_TRUTH",
    "live_readiness_checklist": "CONFIG_RUNTIME_TRUTH",
    "manual_control": "CONFIG_RUNTIME_TRUTH",
    "kill_switch": "CONFIG_RUNTIME_TRUTH",
    "recovery": "RECOVERY_RESTART_TRUTH",
    "restart_state_reconciliation": "RECOVERY_RESTART_TRUTH",
    "startup_reconciliation": "RECOVERY_RESTART_TRUTH",
    "startup_position_reconciliation": "RECOVERY_RESTART_TRUTH",
    "open_trade_recovery": "RECOVERY_RESTART_TRUTH",
    "pending_order_recovery": "RECOVERY_RESTART_TRUTH",
    "broker_recovery": "RECOVERY_RESTART_TRUTH",
    "governance_audit": "AUDIT_REPLAY_TRUTH",
    "decision_raw": "AUDIT_REPLAY_TRUTH",
    "professional_context": "AUDIT_REPLAY_TRUTH",
    "professional_context_raw": "AUDIT_REPLAY_TRUTH",
}

KEYWORD_LAYER_HINTS: Tuple[Tuple[str, str], ...] = (
    ("time", "TIME_CLOCK_TRUTH"),
    ("timestamp", "TIME_CLOCK_TRUTH"),
    ("clock", "TIME_CLOCK_TRUTH"),
    ("schema", "SCHEMA_CONTRACT_TRUTH"),
    ("contract", "SCHEMA_CONTRACT_TRUTH"),
    ("latency", "FRESHNESS_LATENCY_TRUTH"),
    ("freshness", "FRESHNESS_LATENCY_TRUTH"),
    ("age_ms", "FRESHNESS_LATENCY_TRUTH"),
    ("idempotency", "IDEMPOTENCY_DEDUP_TRUTH"),
    ("dedupe", "IDEMPOTENCY_DEDUP_TRUTH"),
    ("duplicate", "IDEMPOTENCY_DEDUP_TRUTH"),
    ("transaction", "TRANSACTION_ATOMICITY_TRUTH"),
    ("atomic", "TRANSACTION_ATOMICITY_TRUTH"),
    ("partial_transaction", "TRANSACTION_ATOMICITY_TRUTH"),
    ("recovery_required", "TRANSACTION_ATOMICITY_TRUTH"),
    ("restart", "RECOVERY_RESTART_TRUTH"),
    ("startup_reconciliation", "RECOVERY_RESTART_TRUTH"),
    ("open_trade_recovery", "RECOVERY_RESTART_TRUTH"),
    ("pending_order_recovery", "RECOVERY_RESTART_TRUTH"),
    ("capital_resync", "RECOVERY_RESTART_TRUTH"),
    ("truth_snapshot_restored", "RECOVERY_RESTART_TRUTH"),
    ("identity", "IDENTITY_CORRELATION_TRUTH"),
    ("correlation", "IDENTITY_CORRELATION_TRUTH"),
    ("scan_id", "IDENTITY_CORRELATION_TRUTH"),
    ("decision_id", "IDENTITY_CORRELATION_TRUTH"),
    ("broker_order_id", "IDENTITY_CORRELATION_TRUTH"),
    ("instrument", "INSTRUMENT_MASTER_TRUTH"),
    ("tradingsymbol", "INSTRUMENT_MASTER_TRUTH"),
    ("session", "MARKET_SESSION_TRUTH"),
    ("candle", "CANDLE_MTF_TRUTH"),
    ("timeframe", "CANDLE_MTF_TRUTH"),
    ("spot", "MARKET_DATA_TRUTH"),
    ("ltp", "MARKET_DATA_TRUTH"),
    ("option", "OPTION_CHAIN_DATA_TRUTH"),
    ("strike", "OPTION_CHAIN_DATA_TRUTH"),
    ("oi", "OPTION_CHAIN_DATA_TRUTH"),
    ("greek", "OPTION_CHAIN_DATA_TRUTH"),
    ("iv", "OPTION_CHAIN_DATA_TRUTH"),
    ("signal", "STRATEGY_SIGNAL_TRUTH"),
    ("strategy", "STRATEGY_SIGNAL_TRUTH"),
    ("prediction", "AI_PREDICTION_TRUTH"),
    ("input_data_quality", "MODEL_FEATURE_TRUTH"),
    ("model_drift", "MODEL_FEATURE_TRUTH"),
    ("model_staleness", "MODEL_FEATURE_TRUTH"),
    ("feature_set", "MODEL_FEATURE_TRUTH"),
    ("feature_snapshot", "MODEL_FEATURE_TRUTH"),
    ("model_version", "MODEL_FEATURE_TRUTH"),
    ("ai", "AI_PREDICTION_TRUTH"),
    ("reject", "DECISION_EXPLANATION_TRUTH"),
    ("reason", "DECISION_EXPLANATION_TRUTH"),
    ("capital", "RISK_CAPITAL_TRUTH"),
    ("risk", "RISK_CAPITAL_TRUTH"),
    ("broker", "BROKER_POSITION_TRUTH"),
    ("position", "BROKER_POSITION_TRUTH"),
    ("order", "EXECUTION_LIFECYCLE_TRUTH"),
    ("execution", "EXECUTION_LIFECYCLE_TRUTH"),
    ("fill", "EXECUTION_LIFECYCLE_TRUTH"),
    ("pnl", "PNL_TRUTH"),
    ("mtm", "PNL_TRUTH"),
    ("alert", "ALERT_EVENT_TRUTH"),
    ("telegram", "ALERT_EVENT_TRUTH"),
    ("report", "REPORT_EXCEL_TRUTH"),
    ("excel", "REPORT_EXCEL_TRUTH"),
    ("config_snapshot", "CONFIG_SNAPSHOT_TRUTH"),
    ("config", "CONFIG_RUNTIME_TRUTH"),
    ("audit", "AUDIT_REPLAY_TRUTH"),
    ("replay", "AUDIT_REPLAY_TRUTH"),
)

LAYER_CATEGORY: Mapping[str, str] = {
    "TIME_CLOCK_TRUTH": "unified_published_time_clock_truth",
    "SCHEMA_CONTRACT_TRUTH": "unified_published_schema_contract_truth",
    "IDENTITY_CORRELATION_TRUTH": "unified_published_identity_correlation_truth",
    "FRESHNESS_LATENCY_TRUTH": "unified_published_freshness_latency_truth",
    "IDEMPOTENCY_DEDUP_TRUTH": "unified_published_idempotency_dedup_truth",
    "TRANSACTION_ATOMICITY_TRUTH": "unified_published_transaction_atomicity_truth",
    "RECOVERY_RESTART_TRUTH": "unified_published_recovery_restart_truth",
    "MODEL_FEATURE_TRUTH": "unified_published_model_feature_truth",
    "INSTRUMENT_MASTER_TRUTH": "unified_published_instrument_master_truth",
    "MARKET_SESSION_TRUTH": "unified_published_market_session_truth",
    "CANDLE_MTF_TRUTH": "unified_published_candle_mtf_truth",
    "MARKET_DATA_TRUTH": "unified_published_market_data_truth",
    "OPTION_CHAIN_DATA_TRUTH": "unified_published_option_chain_truth",
    "STRATEGY_SIGNAL_TRUTH": "unified_published_strategy_signal_truth",
    "AI_PREDICTION_TRUTH": "unified_published_ai_prediction_truth",
    "DECISION_EXPLANATION_TRUTH": "unified_published_decision_explanation_truth",
    "RISK_CAPITAL_TRUTH": "unified_published_capital_risk_truth",
    "BROKER_POSITION_TRUTH": "unified_published_position_broker_truth",
    "EXECUTION_LIFECYCLE_TRUTH": "unified_published_execution_lifecycle_truth",
    "PNL_TRUTH": "unified_published_pnl_truth",
    "ALERT_EVENT_TRUTH": "unified_published_alert_event_truth",
    "REPORT_EXCEL_TRUTH": "unified_published_report_excel_truth",
    "CONFIG_RUNTIME_TRUTH": "unified_published_config_runtime_truth",
    "CONFIG_SNAPSHOT_TRUTH": "unified_published_config_snapshot_truth",
    "AUDIT_REPLAY_TRUTH": "unified_published_audit_replay_truth",
    "UNKNOWN_TRUTH_LAYER": "unified_published_unknown_truth",
}

@dataclass(frozen=True)
class UnifiedPublishedRecord:
    schema_version: str
    timestamp: str
    truth_id: str
    truth_layer: str
    source_category: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    instrument: str
    status: str
    action: str
    reason: str
    publish_mode: str = "CENTRAL_PUBLISH_MODE"
    publish_status: str = "PUBLISHED"
    consumer_contract: str = "Decision, dashboard, Excel/report, alerts and audit must consume or preserve this truth_id when this data is reused."
    no_private_data_contract: str = "Specialist modules may calculate, but shared outputs must be published centrally before reuse."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTruthPublishClassifier:
    """Classifies and stamps every standard log row for central publish mode."""

    def classify(self, category: str, record: Mapping[str, Any]) -> str:
        if category.startswith("unified_published_") or category in {"unified_central_publish_records", "unified_central_publish_status"}:
            return "UNIFIED_TRUTH_ALREADY"
        if category.startswith("unified_"):
            return "UNIFIED_TRUTH_ALREADY"
        if category in LAYER_BY_CATEGORY:
            return LAYER_BY_CATEGORY[category]
        combined = " ".join([category] + [str(k) for k in record.keys()]).lower()
        for keyword, layer in KEYWORD_LAYER_HINTS:
            if keyword in combined:
                return layer
        return "UNKNOWN_TRUTH_LAYER"

    def stamp_record(self, category: str, record: Dict[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        layer = self.classify(category, r)
        truth_id = str(r.get("truth_id") or self.build_truth_id(category, r))
        r.setdefault("truth_id", truth_id)
        r.setdefault("truth_layer", layer)
        r.setdefault("truth_source_category", category)
        r.setdefault("truth_publish_mode", "CENTRAL_PUBLISH_MODE")
        r.setdefault("truth_publish_status", "CENTRAL_PUBLISHED")
        r.setdefault("truth_consumer_contract", "Same truth_id must be preserved when this shared data reaches decision, dashboard, Excel/report, alerts or audit.")
        r.setdefault("no_private_data_contract", "Do not create a separate private/fallback truth for this data when it is reused by multiple modules.")
        r.setdefault("fake_dummy_data", False)
        r.setdefault("dynamic_data_only", True)
        return r

    def build_summary_record(self, category: str, record: Mapping[str, Any]) -> UnifiedPublishedRecord:
        layer = str(record.get("truth_layer") or self.classify(category, record))
        return UnifiedPublishedRecord(
            schema_version=str(record.get("schema_version") or SCHEMA_VERSION),
            timestamp=str(record.get("timestamp") or record.get("logged_at") or datetime.now().isoformat(timespec="seconds")),
            truth_id=str(record.get("truth_id") or self.build_truth_id(category, record)),
            truth_layer=layer,
            source_category=category,
            decision_id=str(record.get("decision_id") or "NO_DECISION"),
            trade_id=str(record.get("trade_id") or "NO_TRADE"),
            snapshot_id=str(record.get("snapshot_id") or record.get("market_snapshot_id") or record.get("option_chain_snapshot_id") or "NO_SNAPSHOT"),
            instrument=str(record.get("instrument") or record.get("symbol") or ""),
            status=str(record.get("status") or record.get("global_status") or record.get("reliability") or "PUBLISHED"),
            action=str(record.get("action") or record.get("final_action") or record.get("gate_action") or "PRESERVE"),
            reason=str(record.get("reason") or record.get("gate_reason") or record.get("no_execution_reason") or record.get("primary_reject_reason") or "Central publish mirror"),
        )

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        layer = str(record.get("truth_layer") or self.classify(category, record))
        if layer == "UNIFIED_TRUTH_ALREADY":
            return []
        summary = self.build_summary_record(category, record).to_dict()
        rows = [("unified_central_publish_records", summary)]
        layer_category = LAYER_CATEGORY.get(layer)
        if layer_category:
            rows.append((layer_category, summary))
        rows.append(("unified_central_publish_status", {
            **summary,
            "status": "CENTRAL_PUBLISH_ACTIVE",
            "action": "PUBLISHED_TO_UNIFIED_TRUTH_HUB",
            "reason": "Record was produced by a specialist module and centrally published for shared decision/dashboard/report/alert/audit consumers.",
        }))
        return rows

    def build_truth_id(self, category: str, record: Mapping[str, Any]) -> str:
        decision_id = str(record.get("decision_id") or "NO_DECISION")
        trade_id = str(record.get("trade_id") or "NO_TRADE")
        snapshot_id = str(record.get("snapshot_id") or record.get("market_snapshot_id") or record.get("option_chain_snapshot_id") or "NO_SNAPSHOT")
        instrument = str(record.get("instrument") or record.get("symbol") or "")
        # Do not include category. The same scan/decision should share one truth_id across categories.
        basis = "|".join([decision_id, trade_id, snapshot_id, instrument])
        if basis.replace("|", "") in {"", "NO_DECISIONNO_TRADENO_SNAPSHOT"}:
            # Startup/system rows still need a stable auditable group; category is only used for rows with no ids.
            basis = "|".join([category, str(record.get("timestamp") or record.get("logged_at") or datetime.now().date())])
        digest = hashlib.sha256(basis.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()
        return "UTH-" + digest
