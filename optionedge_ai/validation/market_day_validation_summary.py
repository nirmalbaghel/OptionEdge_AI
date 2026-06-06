from __future__ import annotations

from dataclasses import dataclass, asdict
from typing import Any, Dict, Iterable, Mapping

# Market-day validation summary must summarize supplied evidence only.
# It must do not fake validation rows, runtime metrics, or PASS market-day evidence.


def _upper(value: Any) -> str:
    return str(value or "").strip().upper()


def _is_true(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def _has(record: Mapping[str, Any], *keys: str) -> bool:
    return any(k in record and record.get(k) not in (None, "", "None", "null") for k in keys)


@dataclass(frozen=True)
class MarketDayValidationSummary:
    total_symbol_scans: int = 0
    normal_scan_count: int = 0
    slow_scan_count: int = 0
    breached_scan_count: int = 0
    data_unsafe_count: int = 0
    scan_timeout_count: int = 0
    missing_depth_count: int = 0
    decision_scan_conflict_count: int = 0
    selected_strategy_none_count: int = 0
    risk_not_evaluated_zero_capital_count: int = 0
    post_decision_backpressure_count: int = 0
    mtf_degraded_count: int = 0
    single_expiry_only_count: int = 0
    stale_context_count: int = 0
    max_loss_risk_budget_block_count: int = 0
    max_loss_probability_block_count: int = 0
    quote_truth_degraded_non_selected_count: int = 0
    no_ltp_as_bid_ask_violation_count: int = 0
    evidence_status: str = "NOT_VERIFIABLE"
    live_readiness_status: str = "NOT_PROVEN_UNTIL_SAFE_PAPER_MARKET_DAY_VALIDATION"
    schema_version: str = "v11_28_142"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def summarize_market_day_records(records: Iterable[Mapping[str, Any]] | None) -> Dict[str, Any]:
    rows = [dict(r) for r in list(records or []) if isinstance(r, Mapping)]
    if not rows:
        return MarketDayValidationSummary().to_dict()
    normal = slow = breached = data_unsafe = scan_timeout = missing_depth = conflicts = 0
    selected_none = risk_zero = backpressure = mtf_degraded = single_expiry = stale_context = ltp_viol = 0
    max_loss_budget = max_loss_probability = quote_degraded = 0
    for r in rows:
        status = _upper(r.get("sla_status") or r.get("scan_health_status") or r.get("final_sla_status"))
        if status in {"OK", "NORMAL"}:
            normal += 1
        if status == "SLOW":
            slow += 1
        if status == "BREACHED" or _is_true(r.get("elapsed_breached")):
            breached += 1
        reason = _upper(r.get("decision_reason_code") or r.get("trading_reason_code") or r.get("primary_reject_reason") or r.get("normalized_reason"))
        if "DATA_UNSAFE" in reason:
            data_unsafe += 1
        if "SCAN_TIMEOUT" in reason or _upper(r.get("timeout_breach_source")) in {"WATCHDOG", "BOTH"}:
            scan_timeout += 1
        missing_depth += int(float(r.get("missing_depth_row_count") or 0)) if str(r.get("missing_depth_row_count") or "0").replace(".", "", 1).isdigit() else 0
        if "DATA_UNSAFE" in reason and _upper(r.get("scan_health_status") or r.get("sla_status")) == "BREACHED":
            # Not a conflict: Phase 3/6 requires coexistence. Count conflict only if one overwrites the other.
            pass
        timeout_health_present = (
            _upper(r.get("rejection_stage")) == "SCAN_SLA_WATCHDOG"
            or _upper(r.get("scan_health_status") or r.get("sla_status")) == "BREACHED"
            or _upper(r.get("timeout_breach_source")) in {"WATCHDOG", "BOTH", "ELAPSED"}
            or _is_true(r.get("watchdog_triggered"))
            or _is_true(r.get("elapsed_breached"))
        )
        if "SCAN_TIMEOUT" in reason and _upper(r.get("decision_status")) in {"NO_TRADE", "REJECTED"} and not timeout_health_present:
            conflicts += 1
        if "MAX_LOSS_RISK_BUDGET_BLOCK" in reason:
            max_loss_budget += 1
        if "MAX_LOSS_PROBABILITY_BLOCK" in reason:
            max_loss_probability += 1
        if _upper(r.get("quote_truth_status")) == "NON_SELECTED_ROW_EXCLUDED" or _upper(r.get("data_truth_status") or r.get("option_chain_data_status")) == "LIVE_DEGRADED_NON_EXECUTABLE":
            quote_degraded += 1
        raw_strategy = r.get("selected_strategy") if "selected_strategy" in r else r.get("selected_strategy_raw")
        display_strategy = r.get("selected_strategy_display")
        if raw_strategy is None and "selected_strategy" in r:
            selected_none += 1
        elif str(raw_strategy if raw_strategy is not None else display_strategy or "").strip().lower() in {"none", "null"}:
            selected_none += 1
        cap_value = r.get("capital_available") if "capital_available" in r else r.get("capital_available_display")
        if _upper(r.get("risk_evaluation_status")) == "NOT_EVALUATED" and str(cap_value) in {"0", "0.0"}:
            risk_zero += 1
        if _upper(r.get("post_decision_event_status")) in {"BACKPRESSURE", "REJECTED"} or _is_true(r.get("post_decision_backpressure")):
            backpressure += 1
        if _upper(r.get("entry_timing_status")) in {"DEGRADED", "UNAVAILABLE", "SKIPPED_HOT_PATH"}:
            mtf_degraded += 1
        if _upper(r.get("expiry_universe_status")) == "SINGLE_EXPIRY_ONLY":
            single_expiry += 1
        if _upper(r.get("external_context_freshness_status") or r.get("context_freshness_status")) in {"PREVIOUS_AVAILABLE_ARCHIVE", "STALE"}:
            stale_context += 1
        if _is_true(r.get("ltp_used_as_bid_ask")) or _upper(r.get("bid_ask_source")) == "LTP_FAKE":
            ltp_viol += 1
    evidence_keys_present = any(_has(r, "decision_reason_code", "scan_health_status", "sla_status", "decision_truth", "scan_health_truth") for r in rows)
    evidence_status = "EVIDENCE_READY" if evidence_keys_present else "NOT_VERIFIABLE"
    return MarketDayValidationSummary(
        total_symbol_scans=len(rows),
        normal_scan_count=normal,
        slow_scan_count=slow,
        breached_scan_count=breached,
        data_unsafe_count=data_unsafe,
        scan_timeout_count=scan_timeout,
        missing_depth_count=missing_depth,
        decision_scan_conflict_count=conflicts,
        selected_strategy_none_count=selected_none,
        risk_not_evaluated_zero_capital_count=risk_zero,
        post_decision_backpressure_count=backpressure,
        mtf_degraded_count=mtf_degraded,
        single_expiry_only_count=single_expiry,
        stale_context_count=stale_context,
        max_loss_risk_budget_block_count=max_loss_budget,
        max_loss_probability_block_count=max_loss_probability,
        quote_truth_degraded_non_selected_count=quote_degraded,
        no_ltp_as_bid_ask_violation_count=ltp_viol,
        evidence_status=evidence_status,
    ).to_dict()
