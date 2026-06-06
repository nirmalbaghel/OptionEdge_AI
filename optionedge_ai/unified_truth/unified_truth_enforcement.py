from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


SCHEMA_VERSION = "11.28.54"

# v11.28.54: hard enforcement is intentionally stage-aware.  It does not require
# post-order layers such as final P&L or alert delivery before an order exists;
# it enforces only the pre-order truth layers that must be trusted before any
# PAPER or LIVE execution can be approved.
DEFAULT_PRE_ORDER_REQUIRED_LAYERS: Tuple[str, ...] = (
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
    "CANDLE_MTF_TRUTH",
    "MARKET_DATA_TRUTH",
    "OPTION_CHAIN_DATA_TRUTH",
    "STRATEGY_SIGNAL_TRUTH",
    "DECISION_EXPLANATION_TRUTH",
    "RISK_CAPITAL_TRUTH",
    "COMMON_DATA_QUALITY_GATE",
    "CONFIG_RUNTIME_TRUTH",
    "CONFIG_SNAPSHOT_TRUTH",
    "MANUAL_OVERRIDE_TRUTH",
)

OPTIONAL_PRE_ORDER_LAYERS: Tuple[str, ...] = (
    "AI_PREDICTION_TRUTH",
    "BROKER_POSITION_TRUTH",
    "EXECUTION_LIFECYCLE_TRUTH",
    "PNL_TRUTH",
    "ALERT_EVENT_TRUTH",
    "REPORT_EXCEL_TRUTH",
    "AUDIT_REPLAY_TRUTH",
)

BLOCK_STATUSES = {
    "BLOCKED",
    "NO_CHAIN_DATA",
    "NO_DATA",
    "STALE",
    "STALE_QUOTE",
    "FRESHNESS_STALE",
    "MISSING_FRESHNESS_EVIDENCE",
    "DUPLICATE_INTENT_BLOCK_REQUIRED",
    "PARTIAL_TRANSACTION",
    "RECOVERY_REQUIRED",
    "RECOVERY_FAILED",
    "OPEN_POSITION_RECOVERY_REQUIRED",
    "PENDING_ORDER_REQUIRES_RECOVERY",
    "PROTECTION_MISSING_AFTER_RESTART",
    "CAPITAL_RESYNC_REQUIRED",
    "MODEL_FEATURE_MISSING",
    "MODEL_INPUT_QUALITY_FAILED",
    "MODEL_STALE",
    "CONFIG_SNAPSHOT_MISSING_REQUIRED",
    "CONFIG_SNAPSHOT_MISSING",
    "MANUAL_OVERRIDE_EVIDENCE_MISSING",
    "LAST_TRUTH_SNAPSHOT_MISSING",
    "IDEMPOTENCY_KEY_MISSING",
    "MISSING",
    "ERROR",
    "BROKER_DESYNC",
    "UNVERIFIED_REQUIRED",
    "MISSING_CENTRAL_READ_LAYER",
}

WARN_STATUSES = {
    "LIVE_PARTIAL",
    "PARTIAL",
    "UNKNOWN",
    "PENDING",
    "UNVERIFIED",
    "OBSERVE_ONLY",
    "DUPLICATE_VISIBLE_ONLY",
    "APPROVED_PENDING_EXECUTION_GATE",
    "MODEL_FEATURE_PARTIAL",
    "MODEL_DRIFT_WARNING",
    "CONFIG_SNAPSHOT_PARTIAL",
    "MANUAL_OVERRIDE_RECORDED",
    "MODEL_CONFIDENCE_LOW",
    "NO_OPEN_EXECUTION_PLAN",
}

ALLOW_STATUSES = {
    "LIVE_FULL",
    "SCHEMA_CONTRACT_VALID",
    "IDENTITY_LINKED",
    "FRESHNESS_OK",
    "FRESHNESS_NOT_APPLICABLE",
    "IDEMPOTENCY_UNIQUE",
    "PRE_ORDER_ATOMICITY_READY",
    "TRANSACTION_IN_PROGRESS",
    "RECOVERY_READY",
    "MODEL_FEATURE_READY",
    "MODEL_NOT_APPLICABLE",
    "RECOVERY_NOT_REQUIRED",
    "OBSERVED",
    "CONFIG_LOCKED",
    "CONFIG_SNAPSHOT_LOCKED",
    "MANUAL_OVERRIDE_NOT_APPLICABLE",
    "REPLAY_READY",
    "EVENT_LINKED",
    "NO_ALERT_REQUIRED",
}


@dataclass(frozen=True)
class UnifiedTruthHardEnforcementResult:
    schema_version: str
    timestamp: str
    truth_id: str
    instrument: str
    stage: str
    mode: str
    enabled: bool
    approved: bool
    status: str
    action: str
    reason: str
    score: float
    required_layers: str
    blocked_layers: str = ""
    warning_layers: str = ""
    missing_layers: str = ""
    gate_reasons: str = ""
    paper_live_scope: str = "PAPER_AND_LIVE_SAME_HARD_GATE"
    no_silent_fallback_policy: str = "Critical missing/stale/partial central truth must block execution; dashboard/report may show it only as warning."
    dynamic_data_only: bool = True
    fake_dummy_data: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedTruthHardEnforcer:
    """Fail-closed pre-order gate for unified truth.

    The enforcer is the fourth step after read-only audit, central publish, and
    central read.  It is deliberately placed immediately before human/mobile
    confirmation/governance/order routing, after existing specialist gates have
    produced their domain results.  It does not replace those gates; it verifies
    that their shared outputs are published under one central truth contract and
    are strong enough for execution.
    """

    def __init__(self, settings: Any = None, hub: Any = None) -> None:
        self.settings = settings
        self.hub = hub
        self.enabled = bool(self._get("unified_truth.hard_enforcement.enabled", True))
        self.fail_closed = bool(self._get("unified_truth.hard_enforcement.fail_closed", True))
        self.min_score = float(self._get("unified_truth.hard_enforcement.min_score", 85.0))
        self.allow_live_partial = bool(self._get("unified_truth.hard_enforcement.allow_live_partial", False))
        required = self._get("unified_truth.hard_enforcement.pre_order_required_layers", None)
        self.required_layers = tuple(required or DEFAULT_PRE_ORDER_REQUIRED_LAYERS)

    def evaluate_pre_order(
        self,
        *,
        decision: Any,
        data_truth: Any = None,
        capital_decision: Any = None,
        executable_plan: Any = None,
        stage: str = "PRE_ORDER_HARD_ENFORCEMENT",
        mode: str = "",
    ) -> Tuple[UnifiedTruthHardEnforcementResult, List[Dict[str, Any]]]:
        ts = datetime.now().isoformat(timespec="seconds")
        if not self.enabled:
            result = UnifiedTruthHardEnforcementResult(
                schema_version=SCHEMA_VERSION,
                timestamp=ts,
                truth_id="DISABLED",
                instrument=str(getattr(decision, "instrument", "UNKNOWN")).upper(),
                stage=stage,
                mode=mode or self._mode(executable_plan, decision),
                enabled=False,
                approved=True,
                status="DISABLED",
                action="ALLOW",
                reason="Unified truth hard enforcement disabled by configuration.",
                score=100.0,
                required_layers=self._join(self.required_layers),
            )
            return result, []

        if self.hub is None:
            result = UnifiedTruthHardEnforcementResult(
                schema_version=SCHEMA_VERSION,
                timestamp=ts,
                truth_id="NO_HUB",
                instrument=str(getattr(decision, "instrument", "UNKNOWN")).upper(),
                stage=stage,
                mode=mode or self._mode(executable_plan, decision),
                enabled=True,
                approved=not self.fail_closed,
                status="BLOCKED" if self.fail_closed else "WARNING",
                action="NO_TRADE" if self.fail_closed else "WARN_ONLY",
                reason="UnifiedTruthHub unavailable; hard enforcement cannot verify central truth.",
                score=0.0,
                required_layers=self._join(self.required_layers),
                blocked_layers="UNIFIED_TRUTH_HUB",
                missing_layers="UNIFIED_TRUTH_HUB",
            )
            return result, []

        rows = self.hub.build_truth_rows(
            decision=decision,
            stage=stage,
            data_truth=data_truth,
            capital_decision=capital_decision,
            execution_record={"status": "PRE_ORDER_PENDING", "mode": mode or self._mode(executable_plan, decision)},
            mode=mode or self._mode(executable_plan, decision),
        )
        layers: Dict[str, Dict[str, Any]] = {}
        truth_id = ""
        for category, row in rows:
            if category == "unified_data_truth" and row.get("truth_id"):
                truth_id = str(row.get("truth_id"))
            layer = str(row.get("layer") or row.get("truth_layer") or "")
            if layer:
                layers[layer] = dict(row)
        if not truth_id:
            for row in layers.values():
                if row.get("truth_id"):
                    truth_id = str(row.get("truth_id"))
                    break

        layer_rows: List[Dict[str, Any]] = []
        blocked: List[str] = []
        warnings: List[str] = []
        missing: List[str] = []
        layer_scores: List[float] = []
        for layer in self.required_layers:
            row = layers.get(layer)
            if not row:
                missing.append(layer)
                blocked.append(f"{layer}:MISSING")
                layer_rows.append(self._layer_status_row(ts, truth_id, decision, stage, mode, layer, {}, "MISSING_REQUIRED_LAYER", 0.0, "NO_TRADE", "Required central truth layer missing."))
                continue
            status = str(row.get("status", "UNKNOWN")).upper()
            action = str(row.get("action", "")).upper()
            score = self._score(row)
            layer_scores.append(score)
            reason = str(row.get("reason") or row.get("gate_reason") or status)
            hard_block = False
            if action == "NO_TRADE" or status in BLOCK_STATUSES:
                hard_block = True
            elif status in WARN_STATUSES and not (self.allow_live_partial and status == "LIVE_PARTIAL"):
                hard_block = True
            elif status not in ALLOW_STATUSES and score < self.min_score:
                hard_block = True
            elif score < self.min_score:
                hard_block = True
            if hard_block:
                blocked.append(f"{layer}:{status}:{reason}")
            elif status not in ALLOW_STATUSES:
                warnings.append(f"{layer}:{status}:{reason}")
            layer_rows.append(self._layer_status_row(ts, truth_id, decision, stage, mode, layer, row, "BLOCKED" if hard_block else "PASSED", score, "NO_TRADE" if hard_block else "ALLOW", reason))

        for layer in OPTIONAL_PRE_ORDER_LAYERS:
            row = layers.get(layer)
            if not row:
                continue
            status = str(row.get("status", "UNKNOWN")).upper()
            score = self._score(row)
            reason = str(row.get("reason") or status)
            if status in BLOCK_STATUSES or str(row.get("action", "")).upper() == "NO_TRADE":
                warnings.append(f"{layer}:{status}:{reason}")
            layer_rows.append(self._layer_status_row(ts, truth_id, decision, stage, mode, layer, row, "OBSERVED", score, str(row.get("action", "OBSERVE")), reason, required=False))

        final_score = round(min(layer_scores) if layer_scores else 0.0, 2)
        approved = not blocked or not self.fail_closed
        status = "APPROVED" if approved else "BLOCKED"
        action = "ALLOW" if approved else "NO_TRADE"
        reason = "Unified truth hard enforcement approved pre-order execution." if approved else blocked[0]
        result = UnifiedTruthHardEnforcementResult(
            schema_version=SCHEMA_VERSION,
            timestamp=ts,
            truth_id=truth_id or "NO_TRUTH_ID",
            instrument=str(getattr(decision, "instrument", "UNKNOWN")).upper(),
            stage=stage,
            mode=mode or self._mode(executable_plan, decision),
            enabled=True,
            approved=approved,
            status=status,
            action=action,
            reason=reason,
            score=final_score,
            required_layers=self._join(self.required_layers),
            blocked_layers=self._join(blocked),
            warning_layers=self._join(warnings),
            missing_layers=self._join(missing),
            gate_reasons=self._join(blocked or warnings),
        )
        return result, layer_rows

    def publish_pre_order(self, logs: Any, **kwargs: Any) -> UnifiedTruthHardEnforcementResult:
        result, layer_rows = self.evaluate_pre_order(**kwargs)
        try:
            logs.log("unified_truth_hard_enforcement", result.to_dict())
            logs.log("unified_hard_enforcement_status", result.to_dict())
            for row in layer_rows:
                logs.log("unified_truth_hard_enforcement_layers", row)
            if not result.approved:
                logs.log("unified_truth_execution_block", result.to_dict())
        except Exception:
            # Logging must never raise inside the trading loop.  The returned
            # result still drives the fail-closed decision.
            pass
        return result

    def should_block_execution(self, result: UnifiedTruthHardEnforcementResult) -> bool:
        return self.enabled and self.fail_closed and not bool(result.approved)

    def _layer_status_row(
        self,
        ts: str,
        truth_id: str,
        decision: Any,
        stage: str,
        mode: str,
        layer: str,
        row: Mapping[str, Any],
        enforcement_status: str,
        score: float,
        action: str,
        reason: str,
        *,
        required: bool = True,
    ) -> Dict[str, Any]:
        return {
            "schema_version": SCHEMA_VERSION,
            "timestamp": ts,
            "truth_id": truth_id or str(row.get("truth_id") or "NO_TRUTH_ID"),
            "instrument": str(getattr(decision, "instrument", row.get("instrument", "UNKNOWN"))).upper(),
            "stage": stage,
            "mode": mode or self._mode(None, decision),
            "truth_layer": layer,
            "layer": layer,
            "required": required,
            "source_status": row.get("status", "MISSING"),
            "source_action": row.get("action", ""),
            "source_reason": row.get("reason", ""),
            "source_score": score,
            "enforcement_status": enforcement_status,
            "enforcement_action": action,
            "enforcement_reason": reason,
            "hard_enforcement_mode": "HARD_ENFORCEMENT_MODE",
            "paper_live_scope": "PAPER_AND_LIVE_SAME_HARD_GATE",
            "no_silent_fallback_policy": "This layer must not be privately reconstructed for execution if central truth is missing/stale/partial.",
        }

    def _mode(self, plan: Any, decision: Any) -> str:
        source = plan or getattr(decision, "execution_plan", None)
        value = getattr(source, "mode", "") if source is not None else ""
        value = getattr(value, "value", value)
        return str(value or self._get("trading.mode", self._get("mode", "PAPER_OR_LIVE_CONTEXT")))

    @staticmethod
    def _score(row: Mapping[str, Any]) -> float:
        try:
            return float(row.get("score", row.get("global_score", 0.0)) or 0.0)
        except Exception:
            return 0.0

    @staticmethod
    def _join(values: Iterable[Any]) -> str:
        if values is None:
            return ""
        if isinstance(values, str):
            return values
        return "; ".join(str(v) for v in values if v not in (None, ""))

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
