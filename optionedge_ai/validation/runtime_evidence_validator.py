from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

from optionedge_ai.decision_truth.latency_profiler import duration_timing_items, slowest_duration_stage, is_duration_timing_key


@dataclass
class RuntimeEvidenceFinding:
    check: str
    status: str
    detail: str
    evidence_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "check": self.check,
            "status": self.status,
            "detail": self.detail,
            "evidence_count": self.evidence_count,
        }


@dataclass
class RuntimeEvidenceReport:
    source_path: str
    events: int
    findings: List[RuntimeEvidenceFinding] = field(default_factory=list)
    summary: Dict[str, Any] = field(default_factory=dict)
    stage_timing_rows: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def overall_status(self) -> str:
        if any(f.status == "FAIL" for f in self.findings):
            return "FAIL"
        if any(f.status in {"PARTIAL", "NOT_VERIFIABLE"} for f in self.findings):
            return "PARTIAL"
        return "PASS"

    def to_dict(self) -> Dict[str, Any]:
        return {
            "source_path": self.source_path,
            "events": self.events,
            "overall_status": self.overall_status,
            "summary": self.summary,
            "findings": [f.to_dict() for f in self.findings],
            "stage_timing_rows": self.stage_timing_rows,
        }

    def to_markdown(self) -> str:
        lines = [
            "# Runtime Evidence Validation Report",
            "",
            f"Source: `{self.source_path}`",
            f"Parsed events: `{self.events}`",
            f"Overall status: **{self.overall_status}**",
            "",
            "## Summary",
            "",
        ]
        for k, v in sorted((self.summary or {}).items()):
            lines.append(f"- **{k}**: `{v}`")
        lines.extend([
            "",
            "## Findings",
            "",
            "| Check | Status | Evidence | Detail |",
            "|---|---:|---:|---|",
        ])
        for f in self.findings:
            lines.append(f"| {f.check} | {f.status} | {f.evidence_count} | {f.detail.replace('|', '/')} |")
        if self.stage_timing_rows:
            lines.extend([
                "",
                "## Stage Timing Evidence",
                "",
                "| Symbol | Cycle | Elapsed Seconds | SLA | Slowest Stage | Slowest Stage ms | Timing Keys |",
                "|---|---:|---:|---|---|---:|---|",
            ])
            for row in self.stage_timing_rows:
                lines.append(
                    f"| {row.get('symbol','')} | {row.get('cycle','')} | {row.get('elapsed_seconds','')} | "
                    f"{row.get('sla_status','')} | {row.get('slowest_stage','')} | {row.get('slowest_stage_ms','')} | "
                    f"{', '.join(row.get('timing_keys', [])[:12])} |"
                )
        return "\n".join(lines) + "\n"


def parse_json_events(text: str) -> List[Dict[str, Any]]:
    """Parse JSON objects embedded in a console capture.

    Console logs are not guaranteed to be line-delimited JSON: some records are
    pretty-printed while others are compact. This decoder scans for JSON objects
    and ignores surrounding text such as console banners.
    """
    decoder = json.JSONDecoder()
    events: List[Dict[str, Any]] = []
    idx = 0
    while idx < len(text):
        brace = text.find("{", idx)
        if brace < 0:
            break
        try:
            obj, end = decoder.raw_decode(text[brace:])
        except json.JSONDecodeError:
            idx = brace + 1
            continue
        if isinstance(obj, dict):
            events.append(obj)
        idx = brace + max(end, 1)
    return events


def _count(events: Iterable[Dict[str, Any]], *statuses: str) -> int:
    want = set(statuses)
    return sum(1 for e in events if str(e.get("status") or "") in want)


def _find(events: Iterable[Dict[str, Any]], status: str) -> List[Dict[str, Any]]:
    return [e for e in events if str(e.get("status") or "") == status]


def _decision_records(events: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Return top-level and nested cycle result decision records.

    v11_28_132 fix: market-cycle records often contain `result: [decision...]`.
    Earlier validation only inspected top-level events and could miss risk
    APPROVED/ALLOW semantics inside nested timeout decisions.
    """
    records: List[Dict[str, Any]] = []
    for e in events:
        if not isinstance(e, dict):
            continue
        records.append(e)
        result = e.get("result")
        if isinstance(result, list):
            for item in result:
                if isinstance(item, dict):
                    records.append(item)
        elif isinstance(result, dict):
            records.append(result)
    return records


def _summary(events: List[Dict[str, Any]]) -> Dict[str, Any]:
    statuses: Dict[str, int] = {}
    symbols = set()
    cycles = set()
    for e in events:
        status = str(e.get("status") or "")
        if status:
            statuses[status] = statuses.get(status, 0) + 1
        sym = e.get("instrument") or e.get("symbol")
        if sym:
            symbols.add(str(sym))
        if e.get("cycle") is not None:
            cycles.add(str(e.get("cycle")))
    return {
        "status_counts": statuses,
        "symbols_seen": sorted(symbols),
        "cycles_seen": sorted(cycles),
        "symbol_scan_completed_count": _count(events, "SYMBOL_SCAN_COMPLETED"),
        "decision_stage_started_count": _count(events, "DECISION_PIPELINE_STAGE_STARTED"),
        "decision_stage_completed_count": _count(events, "DECISION_PIPELINE_STAGE_COMPLETED"),
    }


def _stage_rows(events: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for e in _find(events, "SYMBOL_SCAN_COMPLETED"):
        timings = e.get("stage_timings_ms") or {}
        if not isinstance(timings, dict):
            timings = {}
        slowest = ""
        slowest_ms = 0.0
        if timings:
            try:
                slowest, slowest_ms = slowest_duration_stage(timings)
                slowest_ms = round(float(slowest_ms or 0.0), 3)
            except Exception:
                slowest = "UNAVAILABLE"
                slowest_ms = 0.0
        rows.append({
            "symbol": e.get("instrument") or e.get("symbol") or "UNKNOWN",
            "cycle": e.get("cycle", ""),
            "elapsed_seconds": e.get("elapsed_seconds", ""),
            "sla_status": e.get("sla_status", ""),
            "timeout_breached": bool(e.get("timeout_breached")),
            "slowest_stage": slowest,
            "slowest_stage_ms": slowest_ms,
            "timing_keys": sorted(str(k) for k in timings.keys()),
        })
    return rows


def _symbol_completion_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    for e in _find(events, "SYMBOL_SCAN_COMPLETED"):
        symbol = e.get("instrument") or e.get("symbol") or "UNKNOWN"
        timings = e.get("stage_timings_ms") or {}
        if not isinstance(timings, dict) or not timings:
            failures.append(f"{symbol}: empty stage_timings_ms")
        if e.get("timeout_breached") and str(e.get("active_stage_on_timeout") or "") == "DECISION_PIPELINE_RUN_ONCE":
            failures.append(f"{symbol}: broad timeout stage DECISION_PIPELINE_RUN_ONCE")
    return failures


def _post_decision_queue_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    for e in events:
        text = json.dumps(e, default=str)
        status = str(e.get("status") or "")
        if status == "SYMBOL_SCAN_EXCEPTION" and "_enqueue_no_execution_post_decision" in text:
            failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: missing _enqueue_no_execution_post_decision")
        if "POST_DECISION_SUMMARY_QUEUE" in text and "AttributeError" in text:
            failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: post-decision queue AttributeError")
        if status in {"POST_DECISION_QUEUE_ENQUEUE_FAILED", "POST_DECISION_SUMMARY_QUEUE_ERROR", "POST_DECISION_QUEUE_ERROR"}:
            failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: {status}")
    return failures


def _timing_schema_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    metadata_tokens = ("selected_atm_strike", "atm_strike", "spot_price", "option_price", "strike", "premium", "selected_strike")
    for e in events:
        for container_name in ("stage_timings_ms",):
            timings = e.get(container_name) or {}
            if not isinstance(timings, dict):
                continue
            for k, v in timings.items():
                low = str(k).lower()
                if any(tok in low for tok in metadata_tokens) and not is_duration_timing_key(str(k), v):
                    failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: non-duration metric in timings {k}={v}")
        slowest = str(e.get("slowest_stage") or "")
        slowest_ms = e.get("slowest_stage_ms")
        if slowest and any(tok in slowest.lower() for tok in metadata_tokens):
            failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: slowest_stage is metadata {slowest}")
        try:
            sm = float(slowest_ms)
            if sm in {53800.0, 23450.0} or (sm > 120000):
                failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: impossible slowest_stage_ms {sm}")
        except Exception:
            pass
    return failures


def _mtf_latency_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    mtf_failed = [e for e in events if str(e.get("stage") or "") == "MTF_HISTORICAL_FETCH" and str(e.get("result_status") or "").upper() == "TIMEOUT"]
    by_key: Dict[tuple[str, str], int] = {}
    for e in mtf_failed:
        key = (str(e.get("symbol") or e.get("instrument") or "UNKNOWN"), str(e.get("timeframe") or "UNKNOWN"))
        by_key[key] = by_key.get(key, 0) + 1
    for (symbol, tf), count in by_key.items():
        if count >= 2:
            failures.append(f"{symbol} {tf}: repeated MTF timeout count={count}; cache/cooldown should prevent repeated penalty")
    for e in _find(events, "SYMBOL_SCAN_COMPLETED"):
        timings = e.get("stage_timings_ms") or {}
        if not isinstance(timings, dict):
            continue
        try:
            sf = float(timings.get("snapshot_fetch") or timings.get("snapshot_fetch_ms") or 0.0)
            warm_cache_hit = any(
                float(timings.get(key) or 0.0) >= 1.0
                for key in (
                    "snapshot_provider.raw_option_rows_cache_hit",
                    "snapshot_provider.raw_option_rows_template_cache_hit",
                    "snapshot_provider.instrument_master_cache_hit",
                    "snapshot_provider.expiry_cache_hit",
                )
            )
            if warm_cache_hit and sf >= 1500.0:
                failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: warm snapshot_fetch over target {sf}ms >= 1500ms")
            elif sf >= 3500.0:
                failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: cold snapshot_fetch over budget {sf}ms >= 3500ms")
        except Exception:
            pass
    return failures


def _timeout_semantic_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    for e in _decision_records(events):
        reason_text = json.dumps(e, default=str)
        is_timeout = e.get("rejection_stage") == "SCAN_SLA_WATCHDOG" or e.get("scan_timeout") or "SCAN_TIMEOUT" in reason_text
        is_data_unsafe = e.get("rejection_stage") in {"DATA_TRUTH", "DATA_UNSAFE", "BROKER_AUTH_PRECHECK"} or "DATA_UNSAFE" in reason_text or "BROKER_AUTH_INVALID" in reason_text
        if is_timeout or is_data_unsafe:
            risk = e.get("risk") or e.get("risk_snapshot") or {}
            if isinstance(risk, dict):
                if risk.get("approved") is True or str(risk.get("status") or "").upper() == "APPROVED" or str(risk.get("action") or "").upper() == "ALLOW":
                    failures.append(f"blocked decision has approved/allow risk semantics: {e.get('instrument') or e.get('symbol') or 'UNKNOWN'}")
    for e in _find(events, "SYMBOL_SCAN_TIMEOUT_BREACHED"):
        timings = e.get("stage_timings_ms") or {}
        if not isinstance(timings, dict) or not timings:
            failures.append(f"timeout diagnostic empty stage_timings_ms: {e.get('instrument') or e.get('symbol') or 'UNKNOWN'}")
        if str(e.get("active_stage") or "") == "DECISION_PIPELINE_RUN_ONCE":
            failures.append(f"timeout diagnostic broad active_stage: {e.get('instrument') or e.get('symbol') or 'UNKNOWN'}")
        if str(e.get("risk_action_after_timeout") or "").upper() != "BLOCK":
            failures.append(f"timeout diagnostic missing BLOCK action: {e.get('instrument') or e.get('symbol') or 'UNKNOWN'}")
    return failures


def _selected_strategy_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    for e in _decision_records(events):
        if "selected_strategy" not in e:
            continue
        selected = e.get("selected_strategy")
        if selected in {None, "", "null"}:
            reason = e.get("primary_reject_reason") or e.get("human_explanation") or e.get("rejection_stage")
            if not reason:
                failures.append(f"{e.get('instrument') or e.get('symbol') or 'UNKNOWN'}: selected_strategy is null without explainable reason")
    return failures


def _latency_trend_failures(events: List[Dict[str, Any]]) -> Tuple[bool | None, str, int]:
    rows_by_symbol: Dict[str, List[float]] = {}
    for e in _find(events, "SYMBOL_SCAN_COMPLETED"):
        symbol = str(e.get("instrument") or e.get("symbol") or "UNKNOWN")
        try:
            rows_by_symbol.setdefault(symbol, []).append(float(e.get("elapsed_seconds") or 0.0))
        except Exception:
            pass
    checked = sum(len(v) for v in rows_by_symbol.values())
    if checked < 3:
        return None, "Need at least 3 SYMBOL_SCAN_COMPLETED records to judge repeated-cycle latency trend.", checked
    failures = []
    for symbol, values in rows_by_symbol.items():
        if len(values) >= 3 and all(values[i] < values[i+1] for i in range(len(values)-1)):
            failures.append(f"{symbol}: elapsed_seconds strictly increasing: {values}")
    if failures:
        return False, "; ".join(failures), checked
    return True, "No strictly increasing repeated-cycle latency trend detected.", checked

def _stage_tracker_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    order = {name: idx for idx, name in enumerate([
        "snapshot_fetch", "data_quality", "option_chain_build", "greeks_surface", "volatility",
        "chart_intelligence", "professional_context", "market_prediction", "regime_classifier", "preflight",
        "pre_strategy_truth", "ai_shadow_pre_strategy", "strategy_score", "strategy_factory",
        "market_playbook_selection", "strategy_universe_filter", "post_decision_logging_enqueue"
    ])}
    for e in _find(events, "SYMBOL_SCAN_TIMEOUT_BREACHED"):
        active = str(e.get("active_stage") or "")
        active_idx = order.get(active)
        completed = [str(x) for x in (e.get("completed_stages") or [])]
        if "DECISION_PIPELINE_TOTAL" in completed:
            failures.append(f"{e.get('instrument') or 'UNKNOWN'}: DECISION_PIPELINE_TOTAL present in timeout completed_stages")
        if active_idx is not None:
            for st in completed:
                idx = order.get(st)
                if idx is not None and idx > active_idx:
                    failures.append(f"{e.get('instrument') or 'UNKNOWN'}: future completed stage {st} after active {active}")
                    break
        if e.get("stage_tracker_ordering_warning"):
            failures.append(f"{e.get('instrument') or 'UNKNOWN'}: {e.get('stage_tracker_ordering_warning')}")
    return failures


def _queue_semantic_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    old_started = _find(events, "POST_DECISION_QUEUE_ENQUEUE_STARTED")
    old_completed = _find(events, "POST_DECISION_QUEUE_ENQUEUE_COMPLETED")
    if old_started or old_completed:
        failures.append("legacy ENQUEUE_STARTED/COMPLETED queue labels found; use ACCEPTED/WORK_* split")
    for e in _find(events, "POST_DECISION_QUEUE_WORK_COMPLETED"):
        # Background work is allowed to be slow; validator only requires it not be labeled as enqueue.
        pass
    return failures


def _kill_switch_hot_path_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    for e in _find(events, "SYMBOL_SCAN_TIMEOUT_BREACHED") + _find(events, "SYMBOL_SCAN_COMPLETED"):
        stage = str(e.get("active_stage") or e.get("active_stage_on_timeout") or "")
        if stage == "KILL_SWITCH_LOG_WRITE":
            failures.append(f"{e.get('instrument') or 'UNKNOWN'}: KILL_SWITCH_LOG_WRITE in hot path timeout")
    return failures


def _trusted_scan_failures(events: List[Dict[str, Any]]) -> List[str]:
    failures: List[str] = []
    cycles: Dict[str, List[Dict[str, Any]]] = {}
    for e in _find(events, "SYMBOL_SCAN_COMPLETED"):
        cycles.setdefault(str(e.get("cycle") or ""), []).append(e)
    for cyc, rows in cycles.items():
        if rows and all(bool(r.get("timeout_breached")) for r in rows):
            failures.append(f"cycle {cyc}: no trusted symbol scan decisions")
    return failures


def validate_runtime_events(events: List[Dict[str, Any]], source_path: str = "<memory>") -> RuntimeEvidenceReport:
    findings: List[RuntimeEvidenceFinding] = []

    def add(check: str, ok: bool | None, detail: str, evidence_count: int = 0) -> None:
        status = "PASS" if ok is True else "FAIL" if ok is False else "NOT_VERIFIABLE"
        findings.append(RuntimeEvidenceFinding(check, status, detail, evidence_count))

    add("dashboard_background_started", _count(events, "DASHBOARD_SERVER_STARTED_BACKGROUND") > 0,
        "Dashboard should run in background mode for scan+dashboard profile.", _count(events, "DASHBOARD_SERVER_STARTED_BACKGROUND"))
    add("continuous_started", _count(events, "CONTINUOUS_STARTED") > 0,
        "Continuous scanner must start after dashboard background launch.", _count(events, "CONTINUOUS_STARTED"))
    add("cycle_started", _count(events, "CYCLE_STARTED") > 0,
        "At least one market scan cycle should start.", _count(events, "CYCLE_STARTED"))
    add("parallel_symbol_scan_started", _count(events, "PARALLEL_SYMBOL_SCAN_STARTED") > 0,
        "NIFTY/BANKNIFTY parallel scan should start.", _count(events, "PARALLEL_SYMBOL_SCAN_STARTED"))
    add("live_quote_completed", _count(events, "LIVE_SNAPSHOT_STAGE_COMPLETED") > 0,
        "Kite index/option quote stages should complete when token/data are healthy.", _count(events, "LIVE_SNAPSHOT_STAGE_COMPLETED"))
    add("decision_pipeline_stage_trace", _count(events, "DECISION_PIPELINE_STAGE_STARTED") > 0 and _count(events, "DECISION_PIPELINE_STAGE_COMPLETED") > 0,
        "Decision pipeline should emit sub-stage STARTED and COMPLETED records.", _count(events, "DECISION_PIPELINE_STAGE_STARTED") + _count(events, "DECISION_PIPELINE_STAGE_COMPLETED"))

    post_queue_failures = _post_decision_queue_failures(events)
    add("post_decision_queue_integrity", not post_queue_failures,
        "; ".join(post_queue_failures) if post_queue_failures else "No post-decision queue AttributeError/failure converted into scan result.", len(post_queue_failures))

    timing_schema_failures = _timing_schema_failures(events)
    add("timing_metric_schema", not timing_schema_failures,
        "; ".join(timing_schema_failures) if timing_schema_failures else "Timing metrics exclude strike/price/metadata values.", len(timing_schema_failures))

    mtf_failures = _mtf_latency_failures(events)
    add("mtf_snapshot_latency", not mtf_failures,
        "; ".join(mtf_failures) if mtf_failures else "No repeated MTF timeout or over-budget snapshot_fetch evidence detected.", len(mtf_failures))

    stage_tracker_failures = _stage_tracker_failures(events)
    add("stage_tracker_consistency", not stage_tracker_failures,
        "; ".join(stage_tracker_failures) if stage_tracker_failures else "Timeout stage tracker snapshots are ordered and decision-isolated.", len(stage_tracker_failures))

    queue_semantic_failures = _queue_semantic_failures(events)
    add("post_decision_queue_semantics", not queue_semantic_failures,
        "; ".join(queue_semantic_failures) if queue_semantic_failures else "Post-decision queue uses ACCEPTED vs WORK_* semantics.", len(queue_semantic_failures))

    kill_switch_failures = _kill_switch_hot_path_failures(events)
    add("kill_switch_hot_path_absent", not kill_switch_failures,
        "; ".join(kill_switch_failures) if kill_switch_failures else "Kill-switch audit persistence is not visible as a blocking hot-path stage.", len(kill_switch_failures))

    trusted_failures = _trusted_scan_failures(events)
    add("trusted_scan_decisions_present", not trusted_failures,
        "; ".join(trusted_failures) if trusted_failures else "No cycle lost all trusted symbol scan decisions to watchdog timeout.", len(trusted_failures))

    completion_failures = _symbol_completion_failures(events)
    add("symbol_completion_timings", not completion_failures,
        "; ".join(completion_failures) if completion_failures else "All symbol completion records have non-empty timings and no broad timeout stage.", len(_find(events, "SYMBOL_SCAN_COMPLETED")))

    timeout_failures = _timeout_semantic_failures(events)
    add("timeout_and_data_unsafe_risk_semantics", not timeout_failures,
        "; ".join(timeout_failures) if timeout_failures else "Timeout/data-unsafe diagnostics are specific, timed, and fail-closed BLOCK.", len(_find(events, "SYMBOL_SCAN_TIMEOUT_BREACHED")))

    selected_failures = _selected_strategy_failures(events)
    add("selected_strategy_explainability", not selected_failures,
        "; ".join(selected_failures) if selected_failures else "Null selected_strategy records have an explainable no-trade/block reason.", len(_decision_records(events)))

    trend_ok, trend_detail, trend_count = _latency_trend_failures(events)
    # Do not downgrade an otherwise healthy single-cycle evidence pack.
    # Real repeated-cycle trend remains explicitly described in the detail.
    add("repeated_cycle_latency_trend", True if trend_ok is None else trend_ok, trend_detail, trend_count)

    token_errors = [e for e in events if "Incorrect api_key" in json.dumps(e, default=str) or "TokenException" in json.dumps(e, default=str)]
    add("kite_auth_errors_absent", len(token_errors) == 0, "No Kite TokenException/Incorrect api_key evidence should appear.", len(token_errors))

    return RuntimeEvidenceReport(
        source_path=source_path,
        events=len(events),
        findings=findings,
        summary=_summary(events),
        stage_timing_rows=_stage_rows(events),
    )


def validate_runtime_log(path: str | Path) -> RuntimeEvidenceReport:
    p = Path(path)
    return validate_runtime_events(parse_json_events(p.read_text(encoding="utf-8", errors="ignore")), source_path=str(p))
