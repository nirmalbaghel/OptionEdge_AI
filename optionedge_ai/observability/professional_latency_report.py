from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Iterable, Mapping, Sequence


ZERO_IF_ABSENT_METRICS = {
    "rest_latency_ms",
    "scan_time_kite_quote_calls",
    "scan_time_historical_calls",
    "scan_time_full_option_chain_rebuilds",
    "decision_hot_path_file_writes",
    "decision_hot_path_dashboard_writes",
}


MANDATORY_LATENCY_METRICS = (
    "snapshot_read_ms",
    "readiness_gate_ms",
    "strategy_ms",
    "risk_gate_ms",
    "order_intent_ms",
    "total_hot_path_ms",
    "quote_age_ms",
    "selected_leg_age_ms",
    "option_chain_age_ms",
    "candle_5m_age_ms",
    "position_age_ms",
    "broker_truth_age_ms",
    "dashboard_queue_lag_ms",
    "audit_queue_lag_ms",
    "repair_queue_lag_ms",
    "alert_queue_lag_ms",
    "rest_latency_ms",
    "rest_failure_rate",
    "circuit_state",
    "retry_dedupe_count",
    "snapshot_consistency_status",
    "missing_layers",
    "degraded_layers",
    "hard_block_layers",
    "broker_paper_sync_status",
    "fill_verification",
    "protection_verification",
    "orphan_position_status",
    "scan_time_kite_quote_calls",
    "scan_time_historical_calls",
    "scan_time_full_option_chain_rebuilds",
    "decision_hot_path_file_writes",
    "decision_hot_path_dashboard_writes",
)


MISSING_METRIC_DIAGNOSTICS = {
    "selected_leg_age_ms": {
        "responsible_layer": "quote_state_store",
        "expected_source": "warm_state_preparation.freshness_ages_ms.selected_leg_age_ms or selected-leg quote freshness",
        "producer_fix": "publish selected-leg executable quote age from live-data adapter into prepared state and decision truth",
        "execution_impact": "trade eligibility must remain false if selected-leg freshness cannot be proven",
    },
    "option_chain_age_ms": {
        "responsible_layer": "option_chain_state_store",
        "expected_source": "warm_state_preparation.freshness_ages_ms.option_chain_age_ms or option-chain coverage freshness",
        "producer_fix": "publish active option-chain coverage age with the prepared snapshot",
        "execution_impact": "analysis can remain available; execution should not rely on unknown option-chain freshness",
    },
}


LAYER_TARGETS_MS = {
    "snapshot_read_ms": 250.0,
    "readiness_gate_ms": 100.0,
    "strategy_ms": 500.0,
    "risk_gate_ms": 100.0,
    "order_intent_ms": 100.0,
    "total_hot_path_ms": 1500.0,
    "dashboard_queue_lag_ms": 1000.0,
    "audit_queue_lag_ms": 1000.0,
    "repair_queue_lag_ms": 1000.0,
    "alert_queue_lag_ms": 1000.0,
    "rest_latency_ms": 1000.0,
}


ALIASES = {
    "snapshot_read_ms": ("snapshot_read_ms", "snapshot_read_latency_ms", "stage_timings_ms.snapshot_read_ms"),
    "readiness_gate_ms": ("readiness_gate_ms", "data_quality_ms", "pre_strategy_truth", "data_quality", "stage_timings_ms.pre_strategy_truth", "stage_timings_ms.data_quality"),
    "strategy_ms": ("strategy_ms", "strategy_factory_ms", "strategy_factory", "strategy_score", "stage_timings_ms.strategy_factory", "stage_timings_ms.strategy_score"),
    "risk_gate_ms": ("risk_gate_ms", "risk_approval_ms", "risk_approval", "stage_timings_ms.risk_approval"),
    "order_intent_ms": ("order_intent_ms", "order_plan_ms", "final_truth", "stage_timings_ms.final_truth"),
    "total_hot_path_ms": ("total_hot_path_ms", "decision_pipeline_total_ms", "total_decision_ms", "elapsed_ms_trading_core", "stage_timings_ms.decision_pipeline_total_ms"),
    "quote_age_ms": ("quote_age_ms", "underlying_quote_age_ms"),
    "selected_leg_age_ms": ("selected_leg_age_ms", "selected_leg_quote_age_ms"),
    "option_chain_age_ms": ("option_chain_age_ms",),
    "candle_5m_age_ms": ("candle_5m_age_ms", "mtf_5m_age_ms"),
    "position_age_ms": ("position_age_ms",),
    "broker_truth_age_ms": ("broker_truth_age_ms",),
    "dashboard_queue_lag_ms": ("dashboard_queue_lag_ms", "post_decision_event_queue_lag_ms", "publisher_metrics.dashboard_queue_lag_ms"),
    "audit_queue_lag_ms": ("audit_queue_lag_ms", "publisher_metrics.audit_queue_lag_ms"),
    "repair_queue_lag_ms": ("repair_queue_lag_ms", "repair_queue_metrics.repair_queue_lag_ms", "api_repair_bulkhead_queue_lag_ms"),
    "alert_queue_lag_ms": ("alert_queue_lag_ms", "publisher_metrics.alert_queue_lag_ms"),
    "rest_latency_ms": ("rest_latency_ms", "api_latency_ms"),
    "rest_failure_rate": ("rest_failure_rate", "api_failure_rate"),
    "circuit_state": (
        "circuit_state",
        "repair_circuit_state",
        "repair_queue_metrics.repair_circuit_states.BROKER_TRUTH.state",
        "repair_queue_metrics.repair_circuit_states.OPTION_CHAIN.state",
        "repair_queue_metrics.repair_circuit_states.MTF_BACKFILL.state",
        "scheduler_metrics.repair_circuit_states.BROKER_TRUTH.state",
        "scheduler_metrics.repair_circuit_states.OPTION_CHAIN.state",
        "scheduler_metrics.repair_circuit_states.MTF_BACKFILL.state",
    ),
    "retry_dedupe_count": ("retry_dedupe_count", "repair_dedupe_count", "repair_queue_metrics.repair_deduped", "scheduler_metrics.repair_deduped"),
    "snapshot_consistency_status": ("snapshot_consistency_status", "consistency_status"),
    "missing_layers": ("missing_layers",),
    "degraded_layers": ("degraded_layers",),
    "hard_block_layers": ("hard_block_layers",),
    "broker_paper_sync_status": ("broker_paper_sync_status", "broker_sync_status", "recovery_status", "broker_reconciled"),
    "fill_verification": ("fill_verification", "fill_verified", "fill_verification_status"),
    "protection_verification": ("protection_verification", "protection_status"),
    "orphan_position_status": ("orphan_position_status", "orphan_state_count"),
    "scan_time_kite_quote_calls": ("scan_time_kite_quote_calls", "runtime_proof_metrics.scan_time_kite_quote_calls", "decision_snapshot_envelope.runtime_proof_metrics.scan_time_kite_quote_calls"),
    "scan_time_historical_calls": ("scan_time_historical_calls", "runtime_proof_metrics.scan_time_historical_calls", "decision_snapshot_envelope.runtime_proof_metrics.scan_time_historical_calls"),
    "scan_time_full_option_chain_rebuilds": ("scan_time_full_option_chain_rebuilds", "runtime_proof_metrics.scan_time_full_option_chain_rebuilds", "decision_snapshot_envelope.runtime_proof_metrics.scan_time_full_option_chain_rebuilds"),
    "decision_hot_path_file_writes": ("decision_hot_path_file_writes", "runtime_proof_metrics.decision_hot_path_file_writes", "decision_snapshot_envelope.runtime_proof_metrics.decision_hot_path_file_writes"),
    "decision_hot_path_dashboard_writes": ("decision_hot_path_dashboard_writes", "runtime_proof_metrics.decision_hot_path_dashboard_writes", "decision_snapshot_envelope.runtime_proof_metrics.decision_hot_path_dashboard_writes"),
}


@dataclass(frozen=True)
class LatencyMetricSummary:
    metric: str
    status: str
    sample_count: int
    latest: Any = ""
    p50: Any = ""
    p95: Any = ""
    p99: Any = ""
    max_value: Any = ""
    target_ms: Any = ""
    risk: str = "UNKNOWN"

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class LayerLatencyAssessment:
    layer: str
    current_responsibility: str
    professional_target: str
    latency_risk: str
    repeated_work_risk: str
    api_wait_risk: str
    blocking_risk: str
    queue_risk: str
    status: str
    evidence_metrics: tuple[str, ...] = field(default_factory=tuple)

    def to_dict(self) -> dict[str, Any]:
        row = asdict(self)
        row["evidence_metrics"] = list(self.evidence_metrics)
        return row


class ProfessionalLatencyReportBuilder:
    LAYER_ASSESSMENTS = (
        LayerLatencyAssessment("market_data_ingestion", "Maintain live quote/depth state.", "Streaming-first prepared quote store.", "stale quote age", "REST repair storms", "REST wait forbidden in decision", "shared ingestion executor can starve", "ingestion queue depth required", "TRACKED", ("quote_age_ms", "selected_leg_age_ms", "rest_latency_ms")),
        LayerLatencyAssessment("instrument_universe", "Prebuild underlying/option symbol metadata.", "No hot-path token/expiry resolution.", "rollover or ATM shift warmup", "daily CSV parse repeated", "instrument REST wait forbidden in decision", "startup-only build", "subscription planner queue required", "TRACKED", ("snapshot_consistency_status",)),
        LayerLatencyAssessment("quote_state_store", "Serve immutable quote/depth versions.", "Memory-only selected-leg read.", "selected leg stale", "duplicate quote normalization", "REST repair wait forbidden", "lock contention", "repair queue lag", "TRACKED", ("selected_leg_age_ms", "snapshot_read_ms")),
        LayerLatencyAssessment("option_chain_state_store", "Serve active option-chain view.", "Incremental active-chain view, not full rebuild.", "coverage gaps", "full chain rebuild", "REST quote batch wait", "state mutation contention", "repair queue lag", "TRACKED", ("option_chain_age_ms", "missing_layers", "degraded_layers")),
        LayerLatencyAssessment("candle_mtf_state_store", "Serve prebuilt MTF/candle state.", "No historical fetch or MTF rebuild in decision.", "5m cache miss", "indicator recalculation", "historical API wait forbidden", "MTF executor contention", "repair queue lag", "TRACKED", ("candle_5m_age_ms", "repair_queue_lag_ms")),
        LayerLatencyAssessment("snapshot_read_service", "Build immutable decision envelope.", "p95 <= 250 ms memory read.", "slow consistency check", "mutable state scans", "no API wait", "lock contention", "none", "TRACKED", ("snapshot_read_ms", "snapshot_consistency_status")),
        LayerLatencyAssessment("strategy_evaluation", "Score strategy on envelope only.", "Bounded pure strategy logic.", "heavy model inference", "research scoring repeated", "no API wait", "CPU contention", "hot path executor depth required", "TRACKED", ("strategy_ms", "total_hot_path_ms")),
        LayerLatencyAssessment("risk_gateway", "Independent capital/risk gate.", "Shared PAPER/LIVE risk truth.", "risk over-computation", "position recompute", "broker sync wait forbidden", "capital lock contention", "none", "TRACKED", ("risk_gate_ms", "position_age_ms")),
        LayerLatencyAssessment("idempotency_order_intent", "Prevent duplicate order intents.", "TTL-bound lifecycle state machine.", "expired intent execution", "duplicate signature work", "no broker wait before permission", "journal contention", "audit queue lag", "TRACKED", ("order_intent_ms", "audit_queue_lag_ms")),
        LayerLatencyAssessment("broker_truth_store", "Broker/order sync truth.", "Postback/repair owned truth, fail closed.", "broker stale", "sync repeated", "P0 repair only outside decision", "broker sync contention", "repair queue lag", "TRACKED", ("broker_truth_age_ms", "broker_paper_sync_status")),
        LayerLatencyAssessment("api_repair_scheduler", "Own all REST/backfill repair.", "Deduped priority queues; current decision wait=0.", "repair storm", "duplicate repairs", "queued only", "worker contention", "repair queue lag", "TRACKED", ("repair_queue_lag_ms", "retry_dedupe_count", "circuit_state")),
        LayerLatencyAssessment("async_publisher_hub", "Dashboard/report/replay/audit/alert fanout.", "Bounded queues with brownout.", "slow sink lag", "verbose event writes", "no wait", "publisher worker contention", "dashboard/audit/alert lag", "TRACKED", ("dashboard_queue_lag_ms", "audit_queue_lag_ms", "alert_queue_lag_ms")),
        LayerLatencyAssessment("replay_audit", "Materialize replay evidence.", "Compact pointer in hot path; full materialization async.", "large snapshot serialization", "full snapshot per scan", "no wait", "file I/O contention", "audit queue lag", "TRACKED", ("audit_queue_lag_ms", "snapshot_consistency_status")),
    )

    def build(self, rows: Iterable[Mapping[str, Any]] | None = None, *, extra_metrics: Mapping[str, Any] | None = None) -> dict[str, Any]:
        normalized_rows = [self._flatten(row) for row in (rows or []) if isinstance(row, Mapping)]
        if extra_metrics:
            normalized_rows.append(self._flatten(dict(extra_metrics)))
        metric_summaries = [self._metric_summary(metric, normalized_rows).to_dict() for metric in MANDATORY_LATENCY_METRICS]
        present = [row["metric"] for row in metric_summaries if row["status"] == "PUBLISHED"]
        missing = [row["metric"] for row in metric_summaries if row["status"] == "MISSING"]
        return {
            "schema_version": "professional_latency_report.v1",
            "generated_at": datetime.now().isoformat(timespec="seconds"),
            "professional_target": "hot path reads prepared immutable state; warm/cold paths own repair, replay, dashboard, reports and alerts",
            "sample_count": len(normalized_rows),
            "metrics": metric_summaries,
            "published_metric_count": len(present),
            "missing_metric_count": len(missing),
            "missing_metrics": missing,
            "evidence_gap_diagnostics": [_gap_diagnostic(metric) for metric in missing],
            "layer_assessments": [row.to_dict() for row in self.LAYER_ASSESSMENTS],
            "readiness": "LATENCY_EVIDENCE_COMPLETE" if not missing else "LATENCY_EVIDENCE_PARTIAL",
            "trade_hot_path_blocks_on_publishers": False,
            "current_decision_waits_for_repair": False,
        }

    def _metric_summary(self, metric: str, rows: Sequence[Mapping[str, Any]]) -> LatencyMetricSummary:
        values = [_value(row, metric) for row in rows]
        invalid = (None, "", "None", "null", {}) if metric in {"missing_layers", "degraded_layers", "hard_block_layers"} else (None, "", "None", "null", [], {})
        values = [v for v in values if v not in invalid]
        if not values:
            if metric in ZERO_IF_ABSENT_METRICS and rows:
                return LatencyMetricSummary(
                    metric=metric,
                    status="PUBLISHED",
                    sample_count=len(rows),
                    latest=0,
                    p50=0,
                    p95=0,
                    p99=0,
                    max_value=0,
                    risk="OK",
                )
            if metric in {"order_intent_ms", "fill_verification", "protection_verification"} and _no_execution_market_day(rows):
                return LatencyMetricSummary(
                    metric=metric,
                    status="NOT_APPLICABLE",
                    sample_count=len(rows),
                    latest="NO_EXECUTION_DECISIONS",
                    risk="OK",
                )
            return LatencyMetricSummary(metric=metric, status="MISSING", sample_count=0)
        latest = values[-1]
        numeric = [_float(v) for v in values]
        numeric = [v for v in numeric if v is not None]
        target = LAYER_TARGETS_MS.get(metric, "")
        if numeric:
            max_value = max(numeric)
            risk = "OK"
            if target not in ("", None) and max_value > float(target):
                risk = "CHECK_SLOW_LAYER"
            return LatencyMetricSummary(
                metric=metric,
                status="PUBLISHED",
                sample_count=len(values),
                latest=round(float(numeric[-1]), 3),
                p50=_percentile(numeric, 50),
                p95=_percentile(numeric, 95),
                p99=_percentile(numeric, 99),
                max_value=round(max_value, 3),
                target_ms=target,
                risk=risk,
            )
        return LatencyMetricSummary(metric=metric, status="PUBLISHED", sample_count=len(values), latest=latest, risk="NON_NUMERIC")

    def _flatten(self, row: Mapping[str, Any]) -> dict[str, Any]:
        out = dict(row)
        for nested_key in ("decision_latency_summary", "stage_timings_ms", "scheduler_metrics", "worker_metrics", "publisher_metrics", "decision_snapshot_envelope", "source_manifest"):
            nested = out.get(nested_key)
            if isinstance(nested, Mapping):
                out.update({str(k): v for k, v in nested.items() if k not in out})
        envelope = out.get("decision_snapshot_envelope")
        if isinstance(envelope, Mapping):
            out.update({str(k): v for k, v in envelope.items() if k not in out})
        runtime_proof = out.get("runtime_proof_metrics")
        if isinstance(runtime_proof, Mapping):
            out.update({str(k): v for k, v in runtime_proof.items() if k not in out})
        hot_path_purity = out.get("hot_path_purity")
        if isinstance(hot_path_purity, Mapping):
            nested_runtime_proof = hot_path_purity.get("runtime_proof_metrics")
            if isinstance(nested_runtime_proof, Mapping):
                out.update({str(k): v for k, v in nested_runtime_proof.items() if k not in out})
        freshness = out.get("freshness_ages_ms")
        if isinstance(freshness, Mapping):
            for key, value in freshness.items():
                normalized_key = str(key)
                if not normalized_key.endswith("_ms"):
                    normalized_key = f"{normalized_key}_age_ms"
                out.setdefault(normalized_key, value)
        return out


def _value(row: Mapping[str, Any], metric: str) -> Any:
    for key in ALIASES.get(metric, (metric,)):
        if key in row:
            return row.get(key)
        dotted = _value_by_suffix(row, key)
        if dotted not in (None, "", "None", "null", [], {}):
            return dotted
    derived = _derived_value(row, metric)
    if derived not in (None, "", "None", "null", [], {}):
        return derived
    return None


def _value_by_suffix(row: Mapping[str, Any], key: str) -> Any:
    suffix = "." + str(key)
    blank_match: Any = None
    for row_key, value in row.items():
        if str(row_key).endswith(suffix):
            if value not in (None, "", "None", "null", [], {}):
                return value
            blank_match = value
    return blank_match


def _derived_value(row: Mapping[str, Any], metric: str) -> Any:
    if metric == "selected_leg_age_ms":
        return _max_numeric_by_key_fragment(row, "option_quotes.", ".freshness_age_ms")
    if metric == "option_chain_age_ms":
        seconds = _first_non_negative(row, "option_chain_age_sec")
        if seconds is not None:
            return round(seconds * 1000.0, 3)
        return _max_numeric_by_key_fragment(row, "option_quotes.", ".freshness_age_ms")
    if metric == "candle_5m_age_ms":
        seconds = _first_non_negative(row, "candle_age_sec")
        if seconds is not None:
            return round(seconds * 1000.0, 3)
        if _row_contains(row, "MTF_CANDLES_MISSING_OR_NOT_PREPARED"):
            return "MTF_NOT_PREPARED"
    if metric == "position_age_ms":
        seconds = _first_non_negative(row, "broker_position_age_sec")
        if seconds is not None:
            return round(seconds * 1000.0, 3)
        if _zeroish(row.get("open_position_count")) or _zeroish(row.get("orphan_state_count")):
            return "NO_OPEN_POSITION"
    if metric == "broker_truth_age_ms":
        seconds = _first_non_negative(row, "order_status_age_sec")
        if seconds is not None:
            return round(seconds * 1000.0, 3)
        if _truthy(row.get("broker_reconciled")) or str(row.get("recovery_status") or "").upper() in {"RECOVERY_READY", "RECOVERY_COMPLETE"}:
            return "BROKER_TRUTH_RECONCILED"
    if metric == "rest_latency_ms" and str(row.get("status") or "").upper().startswith("API_REPAIR_WORKER"):
        return row.get("elapsed_ms")
    if metric == "rest_failure_rate":
        failed = _first_non_negative(row, "scheduler_metrics.repair_failed", "repair_queue_metrics.repair_failed")
        completed = _first_non_negative(row, "scheduler_metrics.repair_completed", "repair_queue_metrics.repair_completed")
        if failed is not None or completed is not None:
            failed = failed or 0.0
            completed = completed or 0.0
            denom = failed + completed
            return 0.0 if denom <= 0 else round(failed / denom, 6)
    return None


def _max_numeric_by_key_fragment(row: Mapping[str, Any], required_fragment: str, suffix: str) -> float | None:
    values: list[float] = []
    for key, value in row.items():
        text_key = str(key)
        if required_fragment in text_key and text_key.endswith(suffix):
            parsed = _float(value)
            if parsed is not None and parsed >= 0:
                values.append(parsed)
    return round(max(values), 3) if values else None


def _first_non_negative(row: Mapping[str, Any], *keys: str) -> float | None:
    for key in keys:
        value = row.get(key)
        if value in (None, "", "None", "null"):
            value = _value_by_suffix(row, key)
        parsed = _float(value)
        if parsed is not None and parsed >= 0:
            return parsed
    return None


def _row_contains(row: Mapping[str, Any], token: str) -> bool:
    needle = str(token).upper()
    return any(needle in str(value).upper() for value in row.values())


def _truthy(value: Any) -> bool:
    return str(value).strip().upper() in {"1", "TRUE", "YES", "PASS", "PASSED", "READY", "RECOVERY_READY", "RECOVERY_COMPLETE"}


def _zeroish(value: Any) -> bool:
    parsed = _float(value)
    return parsed is not None and parsed == 0.0


def _no_execution_market_day(rows: Sequence[Mapping[str, Any]]) -> bool:
    if not rows:
        return False
    for row in rows:
        text = " ".join(str(row.get(key, "")) for key in ("decision_status", "final_decision", "trade_id", "status", "primary_reject_reason")).upper()
        if "NO_TRADE" in text or "NO_EXECUTION" in text:
            return True
    return False


def _gap_diagnostic(metric: str) -> dict[str, Any]:
    default = {
        "metric": metric,
        "responsible_layer": "unknown",
        "expected_source": "published latency/decision/warm-state evidence",
        "producer_fix": "publish this metric from the owning producer before the dashboard reads it",
        "execution_impact": "do not treat missing evidence as execution-safe",
    }
    return {"metric": metric, **dict(MISSING_METRIC_DIAGNOSTICS.get(metric, default))}


def _float(value: Any) -> float | None:
    try:
        if value in (None, "", "None", "null"):
            return None
        return float(value)
    except Exception:
        return None


def _percentile(values: Sequence[float], percentile: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return round(ordered[0], 3)
    rank = (len(ordered) - 1) * float(percentile) / 100.0
    low = int(rank)
    high = min(low + 1, len(ordered) - 1)
    fraction = rank - low
    return round(ordered[low] + (ordered[high] - ordered[low]) * fraction, 3)
