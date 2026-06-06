from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional


@dataclass
class DecisionTruth:
    """Immutable trading/data/risk decision reason for one symbol scan.

    This is intentionally separate from scan/SLA health.  A decision may be
    DATA_UNSAFE while the scan health is SLA_BREACHED; neither truth is allowed
    to overwrite the other.
    """

    decision_id: str
    symbol: str
    decision_status: str
    trading_reason_code: str
    primary_reject_reason: str = ""
    rejection_stage: str = ""
    selected_strategy: str = ""
    data_truth_status: str = "UNKNOWN"
    created_at: str = ""
    source_decision_reason: str = ""
    immutable_reason_locked: bool = True
    reason_lock_source: str = "DECISION_CREATED"
    decision_completed: bool = True
    decision_truth_version: str = "v11_28_139"

    @classmethod
    def from_decision(cls, decision: Any, *, reason_lock_source: str = "DECISION_CREATED") -> "DecisionTruth":
        status_obj = getattr(decision, "status", "UNKNOWN")
        status = getattr(status_obj, "value", status_obj)
        primary = str(getattr(decision, "primary_reject_reason", "") or "")
        reasons = list(getattr(decision, "reasons", []) or [])
        fallback_reason = primary or (str(reasons[0]) if reasons else "")
        intel = getattr(decision, "decision_intelligence", {}) or {}
        data_truth_status = "UNKNOWN"
        if intel.get("fast_fail_data_unsafe") or "DATA_UNSAFE" in fallback_reason:
            data_truth_status = "UNSAFE"
        elif intel.get("scan_timeout"):
            data_truth_status = "NOT_EVALUATED_DUE_TO_TIMEOUT"
        trading_code = normalize_trading_reason(fallback_reason, intel=intel)
        created = getattr(decision, "timestamp", None)
        return cls(
            decision_id=str(getattr(decision, "decision_id", "") or ""),
            symbol=str(getattr(decision, "instrument", "UNKNOWN") or "UNKNOWN"),
            decision_status=str(status or "UNKNOWN"),
            trading_reason_code=trading_code,
            primary_reject_reason=fallback_reason,
            rejection_stage=str(getattr(decision, "rejection_stage", "") or ""),
            selected_strategy=str(getattr(decision, "selected_strategy", "") or ""),
            data_truth_status=data_truth_status,
            created_at=created.isoformat() if hasattr(created, "isoformat") else datetime.now().isoformat(),
            source_decision_reason=fallback_reason,
            immutable_reason_locked=True,
            reason_lock_source=reason_lock_source,
            decision_completed=not bool(intel.get("scan_timeout") and not fallback_reason),
        )

    @classmethod
    def not_evaluated_due_to_timeout(cls, *, decision_id: str, symbol: str, reason: str, stage: str) -> "DecisionTruth":
        return cls(
            decision_id=decision_id,
            symbol=symbol,
            decision_status="NOT_EVALUATED_DUE_TO_TIMEOUT",
            trading_reason_code="INFRA_SCAN_TIMEOUT_NOT_EVALUATED",
            primary_reject_reason=reason,
            rejection_stage=stage,
            selected_strategy="",
            data_truth_status="NOT_EVALUATED_DUE_TO_TIMEOUT",
            created_at=datetime.now().isoformat(),
            source_decision_reason=reason,
            immutable_reason_locked=True,
            reason_lock_source="SCAN_HEALTH_TIMEOUT_SYNTHETIC",
            decision_completed=False,
        )

    def lock_reason(self, attempted_reason: str, *, source: str) -> "DecisionTruth":
        """Return self unless an explicit future migration chooses to replace it."""
        # Phase 3 invariant: watchdog/scan-health cannot change the trading reason.
        return self

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ScanHealthTruth:
    """SLA/watchdog health for one symbol scan, separate from DecisionTruth."""

    decision_id: str
    symbol: str
    cycle_id: str = ""
    elapsed_ms: float = 0.0
    sla_threshold_ms: float = 0.0
    sla_status: str = "OK"
    elapsed_breached: bool = False
    watchdog_triggered: bool = False
    timeout_breached: bool = False
    timeout_breach_source: str = "NONE"
    timeout_detected_stage: str = ""
    timeout_root_cause: str = ""
    true_longest_stage: str = ""
    top_stage_contributors: List[Dict[str, Any]] = field(default_factory=list)
    decision_created_before_timeout: bool = False
    late_decision_audit_only: bool = False
    scan_health_version: str = "v11_28_139"

    @classmethod
    def from_elapsed(
        cls,
        *,
        decision_id: str,
        symbol: str,
        cycle_id: str = "",
        elapsed_ms: float,
        sla_threshold_ms: float,
        watchdog_triggered: bool = False,
        timeout_detected_stage: str = "",
        stage_timings_ms: Optional[Dict[str, Any]] = None,
        decision_created_before_timeout: bool = False,
        late_decision_audit_only: bool = False,
    ) -> "ScanHealthTruth":
        elapsed_breached = float(elapsed_ms or 0.0) > float(sla_threshold_ms or 0.0) if sla_threshold_ms else False
        timeout_breached = bool(elapsed_breached or watchdog_triggered)
        if elapsed_breached and watchdog_triggered:
            source = "BOTH"
        elif elapsed_breached:
            source = "ELAPSED"
        elif watchdog_triggered:
            source = "WATCHDOG"
        else:
            source = "NONE"
        sla_status = "BREACHED" if timeout_breached else "OK"
        top = top_stage_contributors(stage_timings_ms or {})
        true_longest = str(top[0].get("stage", "")) if top else ""
        root = "WATCHDOG_TRIGGERED" if watchdog_triggered else ("ELAPSED_SLA_BREACH" if elapsed_breached else "")
        if true_longest:
            root = f"{root}:{true_longest}" if root else true_longest
        return cls(
            decision_id=decision_id,
            symbol=symbol,
            cycle_id=cycle_id,
            elapsed_ms=round(float(elapsed_ms or 0.0), 3),
            sla_threshold_ms=round(float(sla_threshold_ms or 0.0), 3),
            sla_status=sla_status,
            elapsed_breached=elapsed_breached,
            watchdog_triggered=bool(watchdog_triggered),
            timeout_breached=timeout_breached,
            timeout_breach_source=source,
            timeout_detected_stage=timeout_detected_stage or "",
            timeout_root_cause=root,
            true_longest_stage=true_longest,
            top_stage_contributors=top,
            decision_created_before_timeout=bool(decision_created_before_timeout),
            late_decision_audit_only=bool(late_decision_audit_only),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_trading_reason(reason: str, *, intel: Optional[Dict[str, Any]] = None) -> str:
    r = str(reason or "").upper()
    intel = intel or {}
    if "DATA_UNSAFE_BID_ASK_DEPTH_MISSING" in r or "BID/ASK" in r or "BID_ASK" in r:
        return "DATA_UNSAFE_BID_ASK_DEPTH_MISSING"
    if "DATA_UNSAFE" in r or intel.get("fast_fail_data_unsafe"):
        return "DATA_UNSAFE"
    if "SCAN_TIMEOUT" in r or intel.get("scan_timeout"):
        return "INFRA_SCAN_TIMEOUT_NOT_EVALUATED"
    if (
        "MTF_CONFIRMATION_MISSING" in r
        or "MTF CANDLES UNAVAILABLE" in r
        or "MTF DATA UNAVAILABLE" in r
        or "CANNOT APPROVE BLIND TRADE" in r
    ):
        return "MTF_CONFIRMATION_MISSING"
    if "NO_APPROVED_EXECUTABLE_STRATEGY" in r:
        return "NO_APPROVED_EXECUTABLE_STRATEGY"
    if "UNCLASSIFIED_REJECTION" in r:
        return "UNCLASSIFIED_REJECTION"
    if not r:
        return "UNKNOWN"
    return r[:120]


def top_stage_contributors(stage_timings_ms: Dict[str, Any], limit: int = 3) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for stage, value in (stage_timings_ms or {}).items():
        if str(stage).upper() in {"DECISION_PIPELINE_TOTAL", "DECISION_PIPELINE_TOTAL_MS"}:
            continue
        try:
            ms = float(value or 0.0)
        except Exception:
            continue
        out.append({"stage": str(stage), "duration_ms": round(ms, 3)})
    out.sort(key=lambda x: x.get("duration_ms", 0.0), reverse=True)
    return out[:limit]


def attach_truth(decision: Any, *, scan_health: ScanHealthTruth | None = None, decision_truth: DecisionTruth | None = None) -> Any:
    if decision is None:
        return decision
    intel = getattr(decision, "decision_intelligence", None)
    if not isinstance(intel, dict):
        intel = {}
        try:
            setattr(decision, "decision_intelligence", intel)
        except Exception:
            return decision
    dt = decision_truth or DecisionTruth.from_decision(decision)
    intel["decision_truth"] = dt.to_dict()
    # Backward-compatible aliases; authoritative truth remains nested.
    intel["decision_truth_version"] = dt.decision_truth_version
    if scan_health is not None:
        intel["scan_health_truth"] = scan_health.to_dict()
        intel["scan_health_status"] = scan_health.sla_status
        intel["elapsed_breached"] = scan_health.elapsed_breached
        intel["watchdog_triggered"] = scan_health.watchdog_triggered
        intel["timeout_breach_source"] = scan_health.timeout_breach_source
        intel["timeout_breached"] = scan_health.timeout_breached
    return decision
