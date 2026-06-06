from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List, Mapping, Tuple

SCHEMA_VERSION = "11.28.63"
MODEL_FEATURE_TRUTH_LAYER = "MODEL_FEATURE_TRUTH"

AI_CATEGORY_HINTS: Tuple[str, ...] = (
    "market_prediction",
    "prediction_risk",
    "ai_shadow",
    "ai_feature_store",
    "ai_prediction",
    "model_feature",
    "model_inference",
    "prediction",
)
AI_FIELD_HINTS: Tuple[str, ...] = (
    "model_version",
    "model_name",
    "model_id",
    "feature_snapshot_id",
    "feature_set_version",
    "prediction_confidence",
    "prediction_score",
    "prediction_reason",
    "model_staleness",
    "input_data_quality",
    "feature_quality",
)
BAD_INPUT_QUALITY: Tuple[str, ...] = (
    "MISSING",
    "STALE",
    "PARTIAL",
    "LOW",
    "POOR",
    "ERROR",
    "INVALID",
    "UNKNOWN",
)


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _norm(value: Any) -> str:
    if value in (None, "", "None", "null", "NULL", "NaN", "—"):
        return ""
    return str(value).strip()


def _upper(value: Any) -> str:
    return _norm(value).upper()


def _num(value: Any, default: float = 0.0) -> float:
    try:
        return float(value if value not in (None, "") else default)
    except Exception:
        return default


def _truth_id(category: str, record: Mapping[str, Any]) -> str:
    raw = "|".join(
        _norm(record.get(k))
        for k in (
            "truth_id",
            "decision_id",
            "signal_id",
            "snapshot_id",
            "market_snapshot_id",
            "feature_snapshot_id",
            "model_version",
            "instrument",
            "symbol",
        )
    )
    if not raw.replace("|", ""):
        raw = f"{category}|{_now()}"
    return "UTH-" + hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:18].upper()


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", "—"):
            return value
    return default


def _text_contains(text: str, tokens: Iterable[str]) -> bool:
    t = text.lower()
    return any(tok.lower() in t for tok in tokens)


def _confidence(value: Any) -> float:
    n = _num(value, -1.0)
    if n < 0:
        return -1.0
    if 0 <= n <= 1:
        return round(n * 100.0, 2)
    return round(n, 2)


@dataclass(frozen=True)
class ModelFeatureTruthResult:
    schema_version: str
    timestamp: str
    truth_id: str
    correlation_id: str
    source_category: str
    instrument: str
    model_feature_status: str
    model_feature_action: str
    model_feature_score: float
    model_feature_reason: str
    model_version: str
    model_name: str
    model_family: str
    feature_snapshot_id: str
    feature_set_version: str
    feature_source: str
    feature_count: int
    feature_hash: str
    input_data_quality: str
    prediction_direction: str
    prediction_confidence: float
    prediction_reason: str
    model_staleness: str
    model_age_seconds: float
    model_drift_status: str
    replay_ready: bool
    audit_preserved: bool
    hard_gate_contract: str = "If AI/prediction output contributes to decision, model_version, feature_snapshot_id, input_data_quality, confidence, reason and staleness must be preserved for dashboard/report/audit/replay."
    paper_live_scope: str = "PAPER_AND_LIVE_SAME_MODEL_FEATURE_TRUTH"
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True
    truth_layer: str = MODEL_FEATURE_TRUTH_LAYER

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedModelFeatureTruthAuthority:
    """Central model/feature truth for AI/prediction replayability.

    Specialist AI modules may still calculate predictions, but any reusable AI
    output must publish the exact model/version/features/input-quality/reason that
    influenced the decision.  Non-AI rows are stamped as MODEL_NOT_APPLICABLE so
    hard enforcement can require this layer without blocking ordinary non-AI rows.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.enabled = bool(self._get("unified_truth.model_feature.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.model_feature.fail_closed_when_ai_used", True))
        self.max_model_age_seconds = float(self._get("unified_truth.model_feature.max_model_age_seconds", 86400 * 30))
        self.min_confidence_for_ai_gate = float(self._get("unified_truth.model_feature.min_confidence_pct", 0.0))

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        if not self.enabled:
            r.setdefault("model_feature_status", "DISABLED")
            r.setdefault("model_feature_action", "ALLOW")
            return r
        if str(category).startswith("unified_model_feature") or str(category).startswith("unified_published_model_feature"):
            return r
        result = self.evaluate_record(category, r)
        r["model_feature_status"] = result.model_feature_status
        r["model_feature_action"] = result.model_feature_action
        r["model_feature_score"] = result.model_feature_score
        r["model_feature_reason"] = result.model_feature_reason
        r["model_version"] = _first(r.get("model_version"), result.model_version)
        r["model_name"] = _first(r.get("model_name"), result.model_name)
        r["model_family"] = _first(r.get("model_family"), result.model_family)
        r["feature_snapshot_id"] = _first(r.get("feature_snapshot_id"), result.feature_snapshot_id)
        r["feature_set_version"] = _first(r.get("feature_set_version"), result.feature_set_version)
        r["feature_source"] = _first(r.get("feature_source"), result.feature_source)
        r["feature_count"] = _first(r.get("feature_count"), result.feature_count)
        r["feature_hash"] = _first(r.get("feature_hash"), result.feature_hash)
        r["input_data_quality"] = _first(r.get("input_data_quality"), r.get("prediction_input_quality"), result.input_data_quality)
        r["prediction_confidence"] = _first(r.get("prediction_confidence"), r.get("confidence"), result.prediction_confidence)
        r["prediction_reason"] = _first(r.get("prediction_reason"), r.get("reason"), result.prediction_reason)
        r["model_staleness"] = _first(r.get("model_staleness"), result.model_staleness)
        r["model_age_seconds"] = _first(r.get("model_age_seconds"), result.model_age_seconds)
        r["model_drift_status"] = _first(r.get("model_drift_status"), result.model_drift_status)
        r["model_feature_replay_ready"] = result.replay_ready
        r["model_feature_audit_preserved"] = result.audit_preserved
        r["model_feature_truth_layer"] = MODEL_FEATURE_TRUTH_LAYER
        r["model_feature_contract_version"] = SCHEMA_VERSION
        r["model_feature_hard_gate_contract"] = result.hard_gate_contract
        return r

    def evaluate_record(self, category: str, record: Mapping[str, Any]) -> ModelFeatureTruthResult:
        now = str(record.get("timestamp") or record.get("logged_at") or _now())
        tid = str(record.get("truth_id") or _truth_id(category, record))
        source_text = " ".join([str(category)] + [str(k) for k in record.keys()] + [str(record.get(k, "")) for k in ("status", "reason", "message", "stage", "prediction_direction")])
        ai_context = _text_contains(str(category), AI_CATEGORY_HINTS) or _text_contains(source_text, AI_FIELD_HINTS) or str(record.get("truth_layer", "")).upper() in {"AI_PREDICTION_TRUTH", MODEL_FEATURE_TRUTH_LAYER}

        model_version = _norm(_first(record.get("model_version"), record.get("ai_model_version"), record.get("prediction_model_version"), record.get("diagnostics.model_version")))
        model_name = _norm(_first(record.get("model_name"), record.get("model_id"), record.get("ai_model"), record.get("diagnostics.model_name")))
        model_family = _norm(_first(record.get("model_family"), record.get("ai_family"), record.get("diagnostics.model_family"), default="PREDICTION" if ai_context else ""))
        feature_snapshot_id = _norm(_first(record.get("feature_snapshot_id"), record.get("feature_id"), record.get("features_snapshot_id"), record.get("diagnostics.feature_snapshot_id")))
        feature_set_version = _norm(_first(record.get("feature_set_version"), record.get("features_version"), record.get("feature_version")))
        feature_source = _norm(_first(record.get("feature_source"), record.get("input_source"), record.get("diagnostics.feature_source")))
        input_quality = _upper(_first(record.get("input_data_quality"), record.get("prediction_input_quality"), record.get("feature_quality"), record.get("data_quality"), record.get("diagnostics.input_quality"), default="UNKNOWN" if ai_context else "NOT_APPLICABLE"))
        prediction_direction = _norm(_first(record.get("prediction_direction"), record.get("direction"), record.get("bias"), record.get("diagnostics.prediction_direction")))
        confidence_raw = _first(record.get("prediction_confidence"), record.get("prediction_score"), record.get("confidence"), record.get("score"), record.get("diagnostics.prediction_score"), default="")
        prediction_confidence = _confidence(confidence_raw)
        prediction_reason = _norm(_first(record.get("prediction_reason"), record.get("reason"), record.get("diagnostics.prediction_reason"), record.get("message")))
        model_staleness = _upper(_first(record.get("model_staleness"), record.get("model_staleness_status"), record.get("diagnostics.model_staleness"), default="UNKNOWN" if ai_context else "NOT_APPLICABLE"))
        model_age_seconds = _num(_first(record.get("model_age_seconds"), record.get("model_age_sec"), record.get("diagnostics.model_age_seconds"), default=0.0), 0.0)
        model_drift_status = _upper(_first(record.get("model_drift_status"), record.get("drift_status"), record.get("diagnostics.model_drift_status"), default="UNKNOWN" if ai_context else "NOT_APPLICABLE"))

        feature_payload = _first(record.get("features"), record.get("feature_vector"), record.get("feature_snapshot"), record.get("input_features"), default=None)
        feature_count = self._feature_count(feature_payload, record)
        feature_hash = _norm(_first(record.get("feature_hash"), record.get("features_hash"), default=self._feature_hash(feature_payload) if feature_payload is not None else ""))

        if not ai_context:
            status, action, score, reason = "MODEL_NOT_APPLICABLE", "ALLOW_IF_OTHER_GATES_PASS", 100.0, "No AI/model prediction evidence on this row; model-feature truth is not applicable."
        else:
            missing: List[str] = []
            if not model_version:
                missing.append("model_version")
            if not feature_snapshot_id:
                missing.append("feature_snapshot_id")
            if input_quality in {"", "UNKNOWN"}:
                missing.append("input_data_quality")
            if prediction_confidence < 0:
                missing.append("prediction_confidence")
            if not prediction_reason:
                missing.append("prediction_reason")
            if model_staleness in {"", "UNKNOWN"}:
                missing.append("model_staleness")

            bad_quality = any(tok in input_quality for tok in BAD_INPUT_QUALITY if tok != "UNKNOWN")
            stale_model = model_staleness in {"STALE", "EXPIRED", "OUTDATED", "DRIFTED"} or (model_age_seconds > self.max_model_age_seconds > 0)
            low_conf = self.min_confidence_for_ai_gate > 0 and prediction_confidence >= 0 and prediction_confidence < self.min_confidence_for_ai_gate
            drift_bad = model_drift_status in {"DRIFTED", "HIGH_DRIFT", "FAILED", "STALE"}

            if missing and self.fail_closed:
                status, action, score, reason = "MODEL_FEATURE_MISSING", "NO_TRADE", 0.0, f"AI/prediction row is missing replay-critical fields: {', '.join(missing)}."
            elif stale_model:
                status, action, score, reason = "MODEL_STALE", "NO_TRADE" if self.fail_closed else "WARN_ONLY", 35.0, "Model staleness/age is not acceptable for decision-grade prediction truth."
            elif bad_quality:
                status, action, score, reason = "MODEL_INPUT_QUALITY_FAILED", "NO_TRADE" if self.fail_closed else "WARN_ONLY", 40.0, "AI input feature quality is missing/stale/partial/invalid."
            elif drift_bad:
                status, action, score, reason = "MODEL_DRIFT_WARNING", "WARN_ONLY", 75.0, "Model drift warning is present; prediction should not increase execution confidence."
            elif missing:
                status, action, score, reason = "MODEL_FEATURE_PARTIAL", "WARN_ONLY", 70.0, f"AI/prediction row is partially replayable; missing: {', '.join(missing)}."
            elif low_conf:
                status, action, score, reason = "MODEL_CONFIDENCE_LOW", "WARN_ONLY", 75.0, "Prediction confidence is below configured model-feature confidence threshold."
            else:
                status, action, score, reason = "MODEL_FEATURE_READY", "ALLOW_IF_OTHER_GATES_PASS", 100.0, "Model version, feature snapshot, input quality, confidence, reason and staleness are preserved for audit/replay."

        replay_ready = bool(status in {"MODEL_FEATURE_READY", "MODEL_NOT_APPLICABLE"})
        audit_preserved = bool(model_version or feature_snapshot_id or not ai_context)
        return ModelFeatureTruthResult(
            schema_version=SCHEMA_VERSION,
            timestamp=now,
            truth_id=tid,
            correlation_id=str(record.get("correlation_id") or record.get("decision_id") or tid),
            source_category=str(category),
            instrument=_upper(_first(record.get("instrument"), record.get("symbol"), record.get("underlying"), default="")),
            model_feature_status=status,
            model_feature_action=action,
            model_feature_score=round(float(score), 2),
            model_feature_reason=reason,
            model_version=model_version,
            model_name=model_name,
            model_family=model_family,
            feature_snapshot_id=feature_snapshot_id,
            feature_set_version=feature_set_version,
            feature_source=feature_source,
            feature_count=feature_count,
            feature_hash=feature_hash,
            input_data_quality=input_quality,
            prediction_direction=prediction_direction,
            prediction_confidence=prediction_confidence,
            prediction_reason=prediction_reason,
            model_staleness=model_staleness,
            model_age_seconds=round(float(model_age_seconds), 3),
            model_drift_status=model_drift_status,
            replay_ready=replay_ready,
            audit_preserved=audit_preserved,
        )

    def build_layer(self, base: Mapping[str, Any], decision: Any) -> Dict[str, Any]:
        record = dict(base)
        metadata = {}
        chart = getattr(decision, "chart_snapshot", None)
        if chart is not None and isinstance(getattr(chart, "metadata", None), dict):
            metadata.update(getattr(chart, "metadata"))
        prediction = metadata.get("market_prediction", {}) if isinstance(metadata.get("market_prediction", {}), dict) else {}
        for key, value in {
            "model_version": _first(prediction.get("model_version"), metadata.get("model_version"), getattr(decision, "model_version", "")),
            "model_name": _first(prediction.get("model_name"), metadata.get("model_name"), getattr(decision, "model_name", "")),
            "feature_snapshot_id": _first(prediction.get("feature_snapshot_id"), metadata.get("feature_snapshot_id"), getattr(decision, "feature_snapshot_id", "")),
            "feature_set_version": _first(prediction.get("feature_set_version"), metadata.get("feature_set_version"), default=""),
            "input_data_quality": _first(prediction.get("input_quality"), prediction.get("input_data_quality"), metadata.get("prediction_input_quality"), metadata.get("input_data_quality"), default=""),
            "prediction_direction": _first(prediction.get("direction"), prediction.get("bias"), metadata.get("prediction_direction"), getattr(decision, "prediction_direction", "")),
            "prediction_confidence": _first(prediction.get("confidence"), prediction.get("score"), metadata.get("prediction_confidence"), getattr(decision, "prediction_confidence", "")),
            "prediction_reason": _first(prediction.get("reason"), metadata.get("prediction_reason"), default=""),
            "model_staleness": _first(prediction.get("model_staleness"), metadata.get("model_staleness"), default=""),
            "model_age_seconds": _first(prediction.get("model_age_seconds"), metadata.get("model_age_seconds"), default=""),
            "model_drift_status": _first(prediction.get("model_drift_status"), metadata.get("model_drift_status"), default=""),
        }.items():
            if value not in (None, ""):
                record[key] = value
        # Treat model-feature truth as decision-grade only when actual model/feature
        # evidence is present.  Plain directional prediction scores may exist in legacy
        # decisions; those remain covered by AI_PREDICTION_TRUTH and do not fabricate
        # a missing model contract.
        model_evidence_keys = ("model_name", "feature_snapshot_id", "feature_set_version", "input_data_quality", "model_staleness", "model_drift_status")
        if any(record.get(k) not in (None, "") for k in model_evidence_keys):
            record.setdefault("truth_layer", "AI_PREDICTION_TRUTH")
            category = "market_prediction"
            eval_record = record
        else:
            category = "decision_context"
            eval_record = dict(record)
            for legacy_key in ("model_version", "prediction_direction", "prediction_confidence", "prediction_reason", "model_staleness", "model_drift_status", "input_data_quality"):
                eval_record.pop(legacy_key, None)
        result = self.evaluate_record(category, eval_record)
        status = "LIVE_FULL" if result.model_feature_status == "MODEL_FEATURE_READY" else ("MODEL_NOT_APPLICABLE" if result.model_feature_status == "MODEL_NOT_APPLICABLE" else result.model_feature_status)
        action = "ALLOW" if result.model_feature_action.startswith("ALLOW") else result.model_feature_action
        return {
            **dict(base),
            "layer": MODEL_FEATURE_TRUTH_LAYER,
            "truth_layer": MODEL_FEATURE_TRUTH_LAYER,
            "status": status,
            "approved": action != "NO_TRADE" and status not in {"MODEL_FEATURE_MISSING", "MODEL_INPUT_QUALITY_FAILED", "MODEL_STALE"},
            "score": result.model_feature_score,
            "action": action,
            "reason": result.model_feature_reason,
            "reasons": result.model_feature_reason,
            "centralized_truth": True,
            "no_private_module_data": True,
            "diagnostics.model_version": result.model_version,
            "diagnostics.model_name": result.model_name,
            "diagnostics.model_family": result.model_family,
            "diagnostics.feature_snapshot_id": result.feature_snapshot_id,
            "diagnostics.feature_set_version": result.feature_set_version,
            "diagnostics.feature_source": result.feature_source,
            "diagnostics.feature_count": result.feature_count,
            "diagnostics.feature_hash": result.feature_hash,
            "diagnostics.input_data_quality": result.input_data_quality,
            "diagnostics.prediction_direction": result.prediction_direction,
            "diagnostics.prediction_confidence": result.prediction_confidence,
            "diagnostics.prediction_reason": result.prediction_reason,
            "diagnostics.model_staleness": result.model_staleness,
            "diagnostics.model_age_seconds": result.model_age_seconds,
            "diagnostics.model_drift_status": result.model_drift_status,
            "diagnostics.replay_ready": result.replay_ready,
            "diagnostics.audit_preserved": result.audit_preserved,
        }

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> List[Tuple[str, Dict[str, Any]]]:
        if str(category).startswith("unified_model_feature") or str(category).startswith("unified_published_model_feature"):
            return []
        result = self.evaluate_record(category, record)
        row = result.to_dict()
        row.setdefault("timestamp", str(record.get("timestamp") or record.get("logged_at") or row.get("timestamp")))
        row.setdefault("decision_id", str(record.get("decision_id", "")))
        row.setdefault("trade_id", str(record.get("trade_id", "")))
        row.setdefault("snapshot_id", str(record.get("snapshot_id") or record.get("market_snapshot_id") or ""))
        rows: List[Tuple[str, Dict[str, Any]]] = []
        if result.model_feature_status != "MODEL_NOT_APPLICABLE" or str(category).startswith("market_prediction") or str(record.get("truth_layer", "")).upper() == "AI_PREDICTION_TRUTH":
            rows.append(("unified_model_feature_truth", row))
            rows.append(("unified_model_feature_status", row))
            if result.model_feature_action == "NO_TRADE" or result.model_feature_status in {"MODEL_FEATURE_MISSING", "MODEL_INPUT_QUALITY_FAILED", "MODEL_STALE", "MODEL_DRIFT_WARNING", "MODEL_FEATURE_PARTIAL"}:
                rows.append(("unified_model_feature_violations", row))
        return rows

    def _feature_count(self, payload: Any, record: Mapping[str, Any]) -> int:
        explicit = record.get("feature_count")
        if explicit not in (None, ""):
            try:
                return int(float(explicit))
            except Exception:
                return 0
        if isinstance(payload, Mapping):
            return len(payload)
        if isinstance(payload, (list, tuple)):
            return len(payload)
        return 0

    def _feature_hash(self, payload: Any) -> str:
        try:
            raw = json.dumps(payload, sort_keys=True, default=str)
        except Exception:
            raw = str(payload)
        return hashlib.sha256(raw.encode("utf-8", errors="ignore")).hexdigest()[:20].upper()

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
