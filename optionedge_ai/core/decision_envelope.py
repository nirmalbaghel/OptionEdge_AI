from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Dict, Mapping, Tuple

from .scan_status import (
    AdvancedLayerStatus,
    SafetyStatus,
    ScanHealthStatus,
    SideEffectStatus,
    TradingCoreStatus,
)

# Dependency-light stage grouping. Do not import orchestrator/pipeline/dashboard here.
SIDE_EFFECT_STAGES = frozenset({
    "POST_DECISION_SUMMARY_QUEUE",
    "post_decision_logging_enqueue",
    "POST_DECISION_DONE",
    "DECISION_SUMMARY_LOGGING",
    "DASHBOARD_TRUTH_MIRROR",
    "TELEGRAM_ALERT",
    "EXPORT_WRITER",
    "RECOVERY_LOG_WRITE",
    "POSITION_SNAPSHOT_CACHE_READ",
    "sync_logging",
})

ADVANCED_STAGES = frozenset({
    "chart_intelligence",
    "professional_context",
    "market_prediction",
    "greeks_surface",
    "volatility",
    "ai_shadow_pre_strategy",
    "candidate_ai_shadow",
    "MTF_HISTORICAL_FETCH",
    "snapshot_provider.mtf_historical_fetch_ms",
})

SIDE_EFFECT_STAGE_FRAGMENTS = (
    "post_decision",
    "decision_summary_logging",
    "dashboard_truth",
    "telegram",
    "export_writer",
    "sync_logging",
    "recovery_log",
    "position_snapshot_cache_read",
    "data_unsafe_fast_fail_logging",
)

ADVANCED_STAGE_FRAGMENTS = (
    "chart_intelligence",
    "professional_context",
    "market_prediction",
    "event_context",
    "greeks_surface",
    "volatility",
    "ai_shadow",
    "mtf_historical_fetch",
    "historical_fetch",
)

TOTAL_STAGE_FRAGMENTS = (
    "decision_pipeline_total",
    "pipeline_total",
    "symbol_scan_elapsed",
    "live_snapshot_total",
)

SYSTEM_READINESS_MARKERS = (
    "SCAN_TIMEOUT",
    "PIPELINE_STAGE_EXCEPTION",
    "KITE CLIENT UNAVAILABLE",
    "KITE_API_KEY",
    "KITE_ACCESS_TOKEN",
    "KILL_SWITCH",
)

DATA_READINESS_MARKERS = (
    "DATA_UNSAFE",
    "DATA_STALE",
    "DATA_QUALITY_FATAL",
    "OPTION_CHAIN_TRUTH_BLOCK",
    "MTF_DATA_UNAVAILABLE",
    "STALE OPTION QUOTE",
    "FEED STALE",
)

SAFETY_MARKERS = (
    "CAPITAL",
    "RISK",
    "SPREAD",
    "SLIPPAGE",
    "BID/ASK",
    "SELECTED LEG",
    "SAME-DAY",
    "BROKER",
    "PROTECTION",
)


def _upper(value: Any) -> str:
    return str(value or "").upper()


def _stage_aliases(stage: Any) -> tuple[str, ...]:
    raw = str(stage or "").strip()
    if not raw:
        return tuple()
    low = raw.lower()
    aliases = {low}
    leaf = low.split(".")[-1]
    aliases.add(leaf)
    for suffix in ("_in_progress_ms", "_in_progress", "_elapsed_ms", "_ms"):
        for item in list(aliases):
            if item.endswith(suffix):
                aliases.add(item[: -len(suffix)])
    return tuple(sorted(aliases))


def _is_total_stage(stage: Any) -> bool:
    aliases = _stage_aliases(stage)
    return any(fragment in alias for alias in aliases for fragment in TOTAL_STAGE_FRAGMENTS)


def _stage_matches(stage: Any, exact: frozenset[str], fragments: tuple[str, ...]) -> bool:
    exact_lower = {str(item).lower() for item in exact}
    aliases = _stage_aliases(stage)
    if any(alias in exact_lower for alias in aliases):
        return True
    return any(fragment in alias for alias in aliases for fragment in fragments)


def _stage_layer(stage: Any) -> str:
    if _is_total_stage(stage):
        return "TOTAL"
    if _stage_matches(stage, SIDE_EFFECT_STAGES, SIDE_EFFECT_STAGE_FRAGMENTS):
        return "SIDE_EFFECT"
    if _stage_matches(stage, ADVANCED_STAGES, ADVANCED_STAGE_FRAGMENTS):
        return "ADVANCED_LAYER"
    return "TRADING_CORE"


def _stage_sum(stage_timings_ms: Mapping[str, Any], layer: str) -> float:
    total = 0.0
    for key, value in (stage_timings_ms or {}).items():
        if _stage_layer(key) != layer:
            continue
        try:
            total += float(value or 0.0)
        except Exception:
            continue
    return round(total, 3)


@dataclass(frozen=True)
class TradingCoreDecisionEnvelope:
    trading_core_status: str
    safety_status: str
    advanced_status: str
    side_effect_status: str
    trade_eligible: bool
    blocking_layer: str
    blocking_reason: str
    elapsed_ms_trading_core: float
    elapsed_ms_total: float
    decision_created_before_timeout: bool

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ScanDecisionHealthEnvelope:
    trading_core_status: str
    safety_status: str
    advanced_status: str
    side_effect_status: str
    scan_health_status: str
    trade_eligibility_status: str
    system_readiness_status: str
    data_readiness_status: str
    side_effect_timeout: bool
    advanced_timeout: bool
    trading_core_timeout: bool
    timeout_visible_stage: str
    timeout_real_root_stage: str
    timeout_classification_layer: str
    timeout_classification_reason: str
    true_longest_stage: str
    true_longest_stage_ms: float
    top_stage_contributors: Tuple[Dict[str, Any], ...]
    elapsed_ms_trading_core: float
    elapsed_ms_advanced_layers: float
    elapsed_ms_side_effects: float
    elapsed_ms_total: float
    blocking_layer: str
    blocking_reason: str
    decision_created_before_timeout: bool

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        data["top_stage_contributors"] = [dict(x) for x in self.top_stage_contributors]
        return data


def _top_contributors(stage_timings_ms: Mapping[str, Any], limit: int = 5) -> Tuple[Dict[str, Any], ...]:
    rows = []
    for key, value in (stage_timings_ms or {}).items():
        try:
            duration = float(value or 0.0)
        except Exception:
            continue
        if duration <= 0:
            continue
        rows.append({"stage": str(key), "duration_ms": round(duration, 3)})
    rows.sort(key=lambda row: float(row["duration_ms"]), reverse=True)
    return tuple(rows[:limit])


def build_decision_health_envelope(
    *,
    decision_status: Any,
    primary_reject_reason: str,
    rejection_stage: str,
    final_action: str = "",
    elapsed_ms_total: float = 0.0,
    trading_core_budget_ms: float = 5000.0,
    sla_threshold_ms: float = 8000.0,
    watchdog_triggered: bool = False,
    elapsed_breached: bool = False,
    timeout_visible_stage: str = "",
    stage_timings_ms: Mapping[str, Any] | None = None,
    decision_created_before_timeout: bool = False,
) -> ScanDecisionHealthEnvelope:
    """Build a scan/decision health envelope without importing runtime modules."""

    stage_timings_ms = stage_timings_ms or {}
    reason_text = _upper(primary_reject_reason)
    stage_text = _upper(rejection_stage)
    status_text = _upper(getattr(decision_status, "value", decision_status))
    action_text = _upper(final_action)
    contributors = _top_contributors(stage_timings_ms)
    true_longest_stage = contributors[0]["stage"] if contributors else ""
    true_longest_stage_ms = float(contributors[0]["duration_ms"]) if contributors else 0.0
    timeout_visible_stage = str(timeout_visible_stage or rejection_stage or "")
    timeout_real_root_stage = true_longest_stage or timeout_visible_stage

    timeout_layer = _stage_layer(timeout_visible_stage)
    side_effect_timeout = bool((watchdog_triggered or elapsed_breached) and timeout_layer == "SIDE_EFFECT")
    advanced_timeout = bool((watchdog_triggered or elapsed_breached) and timeout_layer == "ADVANCED_LAYER")

    side_effect_ms = _stage_sum(stage_timings_ms, "SIDE_EFFECT")
    advanced_ms = _stage_sum(stage_timings_ms, "ADVANCED_LAYER")
    core_stage_ms = _stage_sum(stage_timings_ms, "TRADING_CORE")
    if stage_timings_ms:
        trading_core_ms = core_stage_ms if core_stage_ms > 0 else max(0.0, round(float(elapsed_ms_total or 0.0) - side_effect_ms - advanced_ms, 3))
    elif (side_effect_timeout or advanced_timeout) and decision_created_before_timeout:
        trading_core_ms = 0.0
    else:
        trading_core_ms = round(float(elapsed_ms_total or 0.0), 3)

    non_core_timeout_after_decision = bool((side_effect_timeout or advanced_timeout) and decision_created_before_timeout)
    system_failure = any(
        marker in reason_text or marker in stage_text
        for marker in SYSTEM_READINESS_MARKERS
        if not (marker == "SCAN_TIMEOUT" and non_core_timeout_after_decision)
    )
    data_failure = any(marker in reason_text or marker in stage_text for marker in DATA_READINESS_MARKERS)
    safety_failure = any(marker in reason_text or marker in stage_text for marker in SAFETY_MARKERS)
    approved = status_text == "APPROVED" or action_text in {"EXECUTE", "APPROVED"}
    effective_watchdog_for_core = bool(watchdog_triggered and not non_core_timeout_after_decision)
    normal_no_trade = status_text == "NO_TRADE" and not (system_failure or data_failure or safety_failure or effective_watchdog_for_core)

    core_budget_breached = bool(trading_core_ms > float(trading_core_budget_ms or 0.0))
    if non_core_timeout_after_decision and core_stage_ms <= 0:
        core_budget_breached = False
    trading_core_timeout = bool((watchdog_triggered and not side_effect_timeout and not advanced_timeout) or core_budget_breached)
    if trading_core_timeout:
        trading_core_status = TradingCoreStatus.TRADING_CORE_TIMEOUT.value
    elif system_failure or data_failure or safety_failure or (status_text in {"REJECTED", "BLOCKED"}):
        trading_core_status = TradingCoreStatus.TRADING_CORE_BLOCKED.value
    else:
        trading_core_status = TradingCoreStatus.TRADING_CORE_OK.value

    if system_failure or (watchdog_triggered and not decision_created_before_timeout):
        safety_status = SafetyStatus.SYSTEM_READINESS_FAILURE.value
    elif data_failure:
        safety_status = SafetyStatus.DATA_READINESS_FAILURE.value
    elif safety_failure or trading_core_status == TradingCoreStatus.TRADING_CORE_BLOCKED.value:
        safety_status = SafetyStatus.SAFETY_BLOCKED.value
    elif approved or normal_no_trade or trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value:
        safety_status = SafetyStatus.PASSED.value
    else:
        safety_status = SafetyStatus.NOT_EVALUATED.value

    if advanced_timeout:
        advanced_status = AdvancedLayerStatus.ADVANCED_LAYER_SKIPPED.value
    elif any(stage in stage_timings_ms for stage in ADVANCED_STAGES):
        advanced_status = AdvancedLayerStatus.USED.value
    else:
        advanced_status = AdvancedLayerStatus.BACKGROUND_PENDING.value

    if side_effect_timeout:
        side_effect_status = SideEffectStatus.SIDE_EFFECT_DELAYED.value
    elif any(stage in stage_timings_ms for stage in SIDE_EFFECT_STAGES):
        side_effect_status = SideEffectStatus.QUEUED.value
    else:
        side_effect_status = SideEffectStatus.NOT_REQUIRED.value

    if trading_core_status == TradingCoreStatus.TRADING_CORE_OK.value and safety_status == SafetyStatus.PASSED.value:
        trade_eligible = approved and not bool(elapsed_breached and trading_core_timeout)
    else:
        trade_eligible = False

    if trading_core_timeout:
        blocking_layer = "TRADING_HOT_PATH"
        blocking_reason = primary_reject_reason or f"Trading core exceeded {trading_core_budget_ms:.0f} ms budget"
    elif system_failure:
        blocking_layer = "SYSTEM_READINESS"
        blocking_reason = primary_reject_reason
    elif data_failure:
        blocking_layer = "DATA_READINESS"
        blocking_reason = primary_reject_reason
    elif safety_failure:
        blocking_layer = "SAFETY_BLOCKING_PATH"
        blocking_reason = primary_reject_reason
    else:
        blocking_layer = ""
        blocking_reason = ""

    scan_health_status = ScanHealthStatus.OK.value
    if watchdog_triggered or elapsed_breached:
        scan_health_status = ScanHealthStatus.BREACHED.value
    elif elapsed_ms_total > float(sla_threshold_ms or 0.0) * 0.25:
        # Preserve old explicit SLA while providing a light normalized health tag.
        scan_health_status = ScanHealthStatus.SLOW.value

    return ScanDecisionHealthEnvelope(
        trading_core_status=trading_core_status,
        safety_status=safety_status,
        advanced_status=advanced_status,
        side_effect_status=side_effect_status,
        scan_health_status=scan_health_status,
        trade_eligibility_status="TRADE_ELIGIBLE" if trade_eligible else "TRADE_BLOCKED_OR_NOT_APPROVED",
        system_readiness_status="FAILED" if system_failure else "OK",
        data_readiness_status="FAILED" if data_failure else "OK",
        side_effect_timeout=side_effect_timeout,
        advanced_timeout=advanced_timeout,
        trading_core_timeout=trading_core_timeout,
        timeout_visible_stage=timeout_visible_stage,
        timeout_real_root_stage=timeout_real_root_stage,
        timeout_classification_layer=timeout_layer,
        timeout_classification_reason=(
            "TIMEOUT_STAGE_MATCHED_SIDE_EFFECT"
            if side_effect_timeout else
            "TIMEOUT_STAGE_MATCHED_ADVANCED_LAYER"
            if advanced_timeout else
            "TIMEOUT_STAGE_CLASSIFIED_AS_TRADING_CORE"
        ),
        true_longest_stage=true_longest_stage,
        true_longest_stage_ms=round(true_longest_stage_ms, 3),
        top_stage_contributors=contributors,
        elapsed_ms_trading_core=round(trading_core_ms, 3),
        elapsed_ms_advanced_layers=round(advanced_ms, 3),
        elapsed_ms_side_effects=round(side_effect_ms, 3),
        elapsed_ms_total=round(float(elapsed_ms_total or 0.0), 3),
        blocking_layer=blocking_layer,
        blocking_reason=blocking_reason,
        decision_created_before_timeout=bool(decision_created_before_timeout),
    )


def apply_decision_health_envelope(decision: Any, envelope: ScanDecisionHealthEnvelope) -> Any:
    """Attach envelope fields to a StrategyDecision-like object."""
    payload = envelope.to_dict()
    intel = getattr(decision, "decision_intelligence", None)
    if not isinstance(intel, dict):
        intel = {}
    intel["trading_core_envelope"] = {
        "trading_core_status": payload["trading_core_status"],
        "safety_status": payload["safety_status"],
        "advanced_status": payload["advanced_status"],
        "side_effect_status": payload["side_effect_status"],
        "trade_eligible": payload["trade_eligibility_status"] == "TRADE_ELIGIBLE",
        "blocking_layer": payload["blocking_layer"],
        "blocking_reason": payload["blocking_reason"],
        "elapsed_ms_trading_core": payload["elapsed_ms_trading_core"],
        "elapsed_ms_total": payload["elapsed_ms_total"],
        "decision_created_before_timeout": payload["decision_created_before_timeout"],
    }
    intel["scan_decision_health_envelope"] = payload
    for key in (
        "trading_core_status",
        "safety_status",
        "advanced_status",
        "side_effect_status",
        "trade_eligibility_status",
        "system_readiness_status",
        "data_readiness_status",
        "blocking_layer",
        "blocking_reason",
        "elapsed_ms_trading_core",
        "elapsed_ms_total",
        "decision_created_before_timeout",
        "timeout_visible_stage",
        "timeout_real_root_stage",
    ):
        intel[key] = payload.get(key)
    decision.decision_intelligence = intel
    return decision
