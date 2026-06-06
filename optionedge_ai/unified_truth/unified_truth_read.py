from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from optionedge_ai.contracts.models import SCHEMA_VERSION
from optionedge_ai.unified_truth.unified_truth_legacy import UnifiedTruthLegacyFallbackPolicy

# v11.28.53: Central Read Mode.
# Central Publish Mode guarantees every shared row is stamped and mirrored.
# Central Read Mode is the complementary consumer contract: dashboard, Excel,
# reports and decision-audit surfaces should first resolve the active truth_id
# and then read layer records from the unified truth snapshots instead of
# silently rebuilding private/fallback versions of reused data.

LAYER_TO_UNIFIED_CATEGORY: Mapping[str, str] = {
    "TIME_CLOCK_TRUTH": "unified_time_clock_truth",
    "SCHEMA_CONTRACT_TRUTH": "unified_schema_contract_truth",
    "IDENTITY_CORRELATION_TRUTH": "unified_identity_correlation_truth",
    "FRESHNESS_LATENCY_TRUTH": "unified_freshness_latency_truth",
    "IDEMPOTENCY_DEDUP_TRUTH": "unified_idempotency_dedup_truth",
    "TRANSACTION_ATOMICITY_TRUTH": "unified_transaction_atomicity_truth",
    "RECOVERY_RESTART_TRUTH": "unified_recovery_restart_truth",
    "MODEL_FEATURE_TRUTH": "unified_model_feature_truth",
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
    "PNL_TRUTH": "unified_pnl_truth",
    "ALERT_EVENT_TRUTH": "unified_alert_event_truth",
    "REPORT_EXCEL_TRUTH": "unified_report_excel_truth",
    "CONFIG_RUNTIME_TRUTH": "unified_config_runtime_truth",
    "CONFIG_SNAPSHOT_TRUTH": "unified_config_snapshot_truth",
    "MANUAL_OVERRIDE_TRUTH": "unified_manual_override_truth",
    "AUDIT_REPLAY_TRUTH": "unified_audit_replay_truth",
    "COMMON_DATA_QUALITY_GATE": "unified_common_data_quality_gate",
}

LAYER_TO_PUBLISHED_CATEGORY: Mapping[str, str] = {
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
    "MANUAL_OVERRIDE_TRUTH": "unified_published_manual_override_truth",
    "AUDIT_REPLAY_TRUTH": "unified_published_audit_replay_truth",
}

CRITICAL_READ_LAYERS: Tuple[str, ...] = (
    "TIME_CLOCK_TRUTH",
    "SCHEMA_CONTRACT_TRUTH",
    "IDENTITY_CORRELATION_TRUTH",
    "FRESHNESS_LATENCY_TRUTH",
    "IDEMPOTENCY_DEDUP_TRUTH",
    "TRANSACTION_ATOMICITY_TRUTH",
    "RECOVERY_RESTART_TRUTH",
    "MODEL_FEATURE_TRUTH",
    "INSTRUMENT_MASTER_TRUTH",
    "MARKET_SESSION_TRUTH",
    "MARKET_DATA_TRUTH",
    "OPTION_CHAIN_DATA_TRUTH",
    "DECISION_EXPLANATION_TRUTH",
    "RISK_CAPITAL_TRUTH",
    "BROKER_POSITION_TRUTH",
    "EXECUTION_LIFECYCLE_TRUTH",
    "CONFIG_RUNTIME_TRUTH",
    "CONFIG_SNAPSHOT_TRUTH",
    "MANUAL_OVERRIDE_TRUTH",
)


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null"):
            return value
    return default


def _ts(row: Mapping[str, Any]) -> str:
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("time"), default=""))


def _inst(row: Mapping[str, Any]) -> str:
    return str(_first(row.get("instrument"), row.get("symbol"), row.get("underlying"), row.get("metadata.instrument"), default="")).upper()


def _score(row: Mapping[str, Any]) -> float:
    try:
        return float(_first(row.get("score"), row.get("global_score"), default=0.0) or 0.0)
    except Exception:
        return 0.0


def _is_negative(row: Mapping[str, Any]) -> bool:
    text = " ".join(str(_first(row.get(k), default="")) for k in ("status", "action", "reason", "gate_action", "gate_reason")).upper()
    return any(token in text for token in ("BLOCK", "NO_TRADE", "STALE", "MISSING", "PARTIAL", "ERROR", "WAIT"))


@dataclass(frozen=True)
class UnifiedReadSnapshot:
    schema_version: str
    timestamp: str
    truth_id: str
    instrument: str
    read_mode: str
    read_status: str
    read_action: str
    read_reason: str
    selected_layers: int
    missing_critical_layers: str
    central_read_contract: str
    no_private_read_contract: str
    no_silent_fallback_policy: str
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTruthCentralReadMode:
    """Resolves the active truth snapshot and exposes central-read rows.

    The class is deliberately pure and non-throwing for dashboard/report usage.
    It does not call brokers or mutate execution flow.  It makes it auditable
    whether a consumer is reading a unified truth_id/layer set, or whether the
    data is still missing/partial and must not be silently treated as complete.
    """

    def build_read_rows(
        self,
        data: Mapping[str, Sequence[Mapping[str, Any]]],
        *,
        instrument: Optional[str] = None,
        truth_id: Optional[str] = None,
    ) -> Dict[str, List[Dict[str, Any]]]:
        ts = datetime.now().isoformat(timespec="seconds")
        selected_truth_id = truth_id or self.resolve_truth_id(data, instrument=instrument)
        layer_rows: List[Dict[str, Any]] = []
        missing: List[str] = []
        for layer in LAYER_TO_UNIFIED_CATEGORY:
            row, source_category = self._select_layer_row(data, layer, selected_truth_id, instrument=instrument)
            if row:
                normalized = dict(row)
                normalized.setdefault("schema_version", SCHEMA_VERSION)
                normalized.setdefault("timestamp", _ts(normalized) or ts)
                normalized.setdefault("truth_id", selected_truth_id or normalized.get("truth_id") or "NO_TRUTH_ID")
                normalized.setdefault("instrument", instrument or _inst(normalized))
                normalized.setdefault("layer", layer)
                normalized.setdefault("truth_layer", layer)
                normalized["central_read_mode"] = "CENTRAL_READ_MODE"
                normalized["central_read_source_category"] = source_category
                normalized["central_read_status"] = "READ_FROM_UNIFIED_TRUTH"
                normalized["central_read_contract"] = "This row is consumed through the active truth_id/layer set; dashboard/report/decision-audit must not rebuild a private version."
                normalized["no_private_read_contract"] = "If this data is reused by multiple places, read the central truth row first and preserve truth_id."
                normalized["no_silent_fallback_policy"] = "Missing or partial central truth must be shown as missing/partial, not silently replaced by private fallback data."
                layer_rows.append(normalized)
            elif layer in CRITICAL_READ_LAYERS:
                missing.append(layer)
                layer_rows.append(self._missing_layer_row(ts, selected_truth_id, instrument, layer))

        read_status = "CENTRAL_READ_READY" if selected_truth_id and not missing else ("CENTRAL_READ_PARTIAL" if selected_truth_id else "NO_CENTRAL_TRUTH")
        read_action = "READ_UNIFIED_TRUTH" if read_status == "CENTRAL_READ_READY" else "WAIT_FOR_UNIFIED_TRUTH"
        read_reason = "All critical layers are readable from central truth snapshot." if not missing and selected_truth_id else ("Missing critical read layers: " + ", ".join(missing) if selected_truth_id else "No active truth_id found for selected filters.")
        snapshot = UnifiedReadSnapshot(
            schema_version=SCHEMA_VERSION,
            timestamp=ts,
            truth_id=selected_truth_id or "NO_TRUTH_ID",
            instrument=(instrument or "ALL").upper(),
            read_mode="CENTRAL_READ_MODE",
            read_status=read_status,
            read_action=read_action,
            read_reason=read_reason,
            selected_layers=len([r for r in layer_rows if r.get("central_read_status") == "READ_FROM_UNIFIED_TRUTH"]),
            missing_critical_layers=", ".join(missing),
            central_read_contract="Dashboard, Excel/report, decision-audit, alerts and replay should read the same active truth_id snapshot before showing or reusing shared data.",
            no_private_read_contract="Specialist modules may calculate and publish; consumers must read centrally when data is reused across surfaces.",
            no_silent_fallback_policy="No fallback-based silent decision/report/dashboard. Partial/missing central truth remains visible and blocks future hard enforcement.",
        ).to_dict()
        status = dict(snapshot)
        status.update({"status": read_status, "action": read_action, "reason": read_reason})
        return {
            "unified_central_read_snapshot": [snapshot],
            "unified_central_read_layers": layer_rows,
            "unified_central_read_status": [status],
            "unified_central_read_contract": [{
                "timestamp": ts,
                "truth_id": selected_truth_id or "NO_TRUTH_ID",
                "instrument": (instrument or "ALL").upper(),
                "status": read_status,
                "contract": "Central publish is not enough: shared consumers must read the active central truth snapshot and preserve truth_id.",
                "decision_contract": "Decision can still compute domain logic, but decision audit/gates must reference central truth rows before final approval hardening.",
                "dashboard_contract": "Dashboard pages should prefer unified_central_read_layers/unified_* truth rows over private fallback rows.",
                "report_contract": "Excel/report exports should use the same truth_id/layer set as dashboard.",
                "paper_live_scope": "PAPER and LIVE use the same central-read truth contract.",
            }],
        }

    def resolve_truth_id(self, data: Mapping[str, Sequence[Mapping[str, Any]]], *, instrument: Optional[str] = None) -> str:
        candidates: List[Mapping[str, Any]] = []
        for category in ("unified_data_truth", "unified_central_publish_records", "unified_central_publish_status"):
            candidates.extend(data.get(category, []) or [])
        if instrument and instrument.upper() != "ALL":
            filt = [r for r in candidates if not _inst(r) or _inst(r) == instrument.upper()]
            if filt:
                candidates = filt
        candidates = [r for r in candidates if r.get("truth_id")]
        if not candidates:
            return ""
        # Prefer explicit unified_data_truth rows over generic publish mirrors, then latest timestamp.
        def rank(row: Mapping[str, Any]) -> Tuple[int, str]:
            cat = str(row.get("log_category") or row.get("source_category") or row.get("truth_source_category") or "")
            preferred = 1 if cat == "unified_data_truth" or row.get("global_status") else 0
            return (preferred, _ts(row))
        return str(sorted(candidates, key=rank)[-1].get("truth_id") or "")

    def _select_layer_row(
        self,
        data: Mapping[str, Sequence[Mapping[str, Any]]],
        layer: str,
        truth_id: str,
        *,
        instrument: Optional[str] = None,
    ) -> Tuple[Dict[str, Any], str]:
        categories = [LAYER_TO_UNIFIED_CATEGORY[layer], LAYER_TO_PUBLISHED_CATEGORY.get(layer, ""), "unified_truth_layers", "unified_central_publish_records"]
        best: List[Tuple[str, Dict[str, Any], str]] = []
        for cat in categories:
            if not cat:
                continue
            for raw in data.get(cat, []) or []:
                row = dict(raw)
                row_layer = str(_first(row.get("layer"), row.get("truth_layer"), default=""))
                if row_layer and row_layer != layer:
                    continue
                if truth_id and str(row.get("truth_id") or "") != truth_id:
                    continue
                if instrument and instrument.upper() != "ALL":
                    rec_inst = _inst(row)
                    if rec_inst and rec_inst != instrument.upper():
                        continue
                best.append((_ts(row), row, cat))
        if not best:
            return {}, ""
        ts, row, cat = sorted(best, key=lambda x: x[0])[-1]
        return row, cat

    def _missing_layer_row(self, ts: str, truth_id: str, instrument: Optional[str], layer: str) -> Dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "timestamp": ts,
            "truth_id": truth_id or "NO_TRUTH_ID",
            "instrument": (instrument or "ALL").upper(),
            "layer": layer,
            "truth_layer": layer,
            "status": "MISSING_CENTRAL_READ_LAYER",
            "score": 0.0,
            "action": "WAIT",
            "reason": f"{layer} is not available in the active central truth snapshot.",
            "central_read_mode": "CENTRAL_READ_MODE",
            "central_read_source_category": "MISSING",
            "central_read_status": "MISSING_CENTRAL_READ_LAYER",
            "central_read_contract": "Missing central truth must remain visible; do not rebuild private/fallback values silently.",
            "no_private_read_contract": "Consumers must not use a private replacement for this shared layer without publishing it centrally.",
            "no_silent_fallback_policy": True,
            "fake_dummy_data": False,
            "dynamic_data_only": True,
        }

    def prefer_central_rows(
        self,
        data: Mapping[str, Sequence[Mapping[str, Any]]],
        layer: str,
        fallback_rows: Sequence[Mapping[str, Any]],
        *,
        instrument: Optional[str] = None,
        truth_id: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Return central rows for a layer when available, otherwise an honest fallback annotation.

        This helper is intentionally conservative. It does not invent values; if
        central truth is missing it returns the original rows stamped as legacy
        fallback candidates so UI/report can show the provenance.
        """
        tid = truth_id or self.resolve_truth_id(data, instrument=instrument)
        central: List[Dict[str, Any]] = []
        for cat in (LAYER_TO_UNIFIED_CATEGORY.get(layer, ""), LAYER_TO_PUBLISHED_CATEGORY.get(layer, "")):
            if not cat:
                continue
            for raw in data.get(cat, []) or []:
                row = dict(raw)
                if tid and str(row.get("truth_id") or "") != tid:
                    continue
                if instrument and instrument.upper() != "ALL":
                    rec_inst = _inst(row)
                    if rec_inst and rec_inst != instrument.upper():
                        continue
                row.setdefault("central_read_mode", "CENTRAL_READ_MODE")
                row.setdefault("central_read_status", "READ_FROM_UNIFIED_TRUTH")
                row.setdefault("truth_layer", layer)
                central.append(row)
        if central:
            return sorted(central, key=_ts)
        # v11.28.55 Legacy Fallback Removal Mode: central-read consumers must not
        # receive legacy rows as if they were a substitute for central truth. When
        # a caller supplies fallback candidates, keep them visible only with an
        # explicit disabled/audit-only contract so dashboards can explain the gap
        # without letting the fallback drive decisions or reports.
        policy = UnifiedTruthLegacyFallbackPolicy()
        return policy.annotate_visible_only(
            fallback_rows,
            layer=layer,
            source_category="central_read_legacy_fallback_candidate",
            truth_id=tid or "NO_TRUTH_ID",
            reason="Central truth row is missing for this layer. Legacy fallback candidates are disabled and visible for audit only.",
        )
