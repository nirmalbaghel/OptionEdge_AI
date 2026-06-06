from __future__ import annotations

import json
import threading
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, Iterator, List, Optional

from .models import DecisionLatencySummary


DEFAULT_STAGE_ORDER = [
    "snapshot_fetch",
    "data_quality",
    "option_chain_build",
    "greeks_surface",
    "event_context",
    "volatility",
    "chart_intelligence",
    "professional_context",
    "market_prediction",
    "regime_classifier",
    "preflight",
    "pre_strategy_truth",
    "ai_shadow_pre_strategy",
    "strategy_score",
    "strategy_factory",
    "market_playbook_selection",
    "strategy_universe_filter",
    "candidate_factory_eval",
    "candidate_trade_precheck",
    "lot_size_resolution",
    "expiry_selection",
    "strike_selection",
    "executable_pricing",
    "rr_ev",
    "pop_ev_audit",
    "candidate_ai_shadow",
    "proposed_greeks",
    "portfolio_snapshot",
    "risk_approval",
    "entry_timing",
    "final_truth",
    "exit_intelligence",
    "final_trade_intelligence",
    "decision_compose",
    "post_decision_logging_enqueue",
    "sync_logging",
]

StageEventSink = Callable[[Dict[str, Any]], None]

_NON_TIMING_KEY_PARTS = {
    "strike", "atm", "selected_atm_strike", "spot", "price", "premium", "score",
    "confidence", "capital", "quantity", "qty", "rows", "row", "oi", "volume",
    "window", "count", "symbol_count", "expiry", "delta", "gamma", "theta",
    "vega", "iv", "pcr",
}

def is_duration_timing_key(key: str, value: Any = None) -> bool:
    """Return True only for actual latency/duration fields.

    v11_28_133: earlier slowest-stage calculation treated metadata such as
    ``snapshot_provider.selected_atm_strike`` as milliseconds, producing false
    values like 53800ms for BANKNIFTY. Timing schema now accepts explicit
    profiler stage names and duration-suffixed keys only, and rejects strike/price
    metadata even when numeric.
    """
    k = str(key or "")
    low = k.lower()
    leaf = low.split(".")[-1]
    if leaf in DEFAULT_STAGE_ORDER:
        return True
    if leaf.endswith("_in_progress_ms") or leaf.endswith("_ms") or leaf.endswith("elapsed_ms") or leaf.endswith("total_ms"):
        # Exclude diagnostic counts/prices that were historically mixed into timing dicts.
        for part in _NON_TIMING_KEY_PARTS:
            if part in leaf and not leaf.endswith(("elapsed_ms", "total_ms")):
                return False
        try:
            if value is not None:
                v = float(value)
                # Runtime stage timings above 2 minutes are implausible for this scanner
                # and usually indicate price/strike metadata contamination.
                if v < 0 or v > 120000:
                    return False
        except Exception:
            return False
        return True
    return False

def duration_timing_items(timings: Dict[str, Any] | None) -> Dict[str, float]:
    out: Dict[str, float] = {}
    for k, v in (timings or {}).items():
        if not is_duration_timing_key(str(k), v):
            continue
        try:
            out[str(k)] = round(float(v), 3)
        except Exception:
            continue
    return out

def slowest_duration_stage(timings: Dict[str, Any] | None) -> tuple[str, float]:
    duration_items = duration_timing_items(timings)
    if not duration_items:
        return "NONE", 0.0
    stage, value = max(duration_items.items(), key=lambda item: float(item[1] or 0.0))
    return stage, float(value or 0.0)




@dataclass
class HotPathFunctionCall:
    stage: str
    function_name: str
    module: str = ""
    category: str = "cpu"
    elapsed_ms: float = 0.0
    count: int = 1
    symbol: str = ""
    cycle: Any = None
    decision_id: str = ""
    cache_status: str = ""
    hot_path_allowed: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage,
            "function_name": self.function_name,
            "module": self.module,
            "category": self.category,
            "elapsed_ms": round(float(self.elapsed_ms or 0.0), 3),
            "count": int(self.count or 1),
            "symbol": self.symbol,
            "cycle": self.cycle,
            "decision_id": self.decision_id,
            "cache_status": self.cache_status,
            "hot_path_allowed": bool(self.hot_path_allowed),
        }


@dataclass
class HotPathFunctionProfiler:
    """Small function-level profiler for scanner hot path root-cause evidence.

    v11_28_135: stage names alone were not enough. This profiler records
    bounded per-function timings and can be attached to decision_intelligence
    and runtime evidence without producing huge logs every scan.
    """

    symbol: str
    decision_id: str
    cycle: Any = None
    enabled: bool = True
    slow_call_threshold_ms: float = 250.0
    calls: List[HotPathFunctionCall] = field(default_factory=list)

    @contextmanager
    def call(
        self,
        stage: str,
        function_name: str,
        *,
        module: str = "",
        category: str = "cpu",
        cache_status: str = "",
        hot_path_allowed: bool = True,
    ) -> Iterator[None]:
        if not self.enabled:
            yield
            return
        start = time.perf_counter()
        try:
            yield
        finally:
            elapsed = (time.perf_counter() - start) * 1000.0
            self.calls.append(HotPathFunctionCall(
                stage=str(stage),
                function_name=str(function_name),
                module=str(module or function_name.rsplit('.', 1)[0] if '.' in function_name else module),
                category=str(category or "cpu"),
                elapsed_ms=elapsed,
                symbol=self.symbol,
                cycle=self.cycle,
                decision_id=self.decision_id,
                cache_status=str(cache_status or ""),
                hot_path_allowed=hot_path_allowed,
            ))

    def top_calls(self, limit: int = 20) -> List[Dict[str, Any]]:
        return [c.to_dict() for c in sorted(self.calls, key=lambda c: c.elapsed_ms, reverse=True)[: max(1, int(limit or 20))]]

    def violations(self) -> List[Dict[str, Any]]:
        return [c.to_dict() for c in self.calls if (not c.hot_path_allowed) or float(c.elapsed_ms or 0.0) >= float(self.slow_call_threshold_ms or 0.0)]

    def stage_totals(self) -> Dict[str, float]:
        totals: Dict[str, float] = {}
        for c in self.calls:
            totals[c.stage] = round(float(totals.get(c.stage, 0.0)) + float(c.elapsed_ms or 0.0), 3)
        return totals

    def summary(self, limit: int = 20) -> Dict[str, Any]:
        return {
            "status": "HOT_PATH_FUNCTION_PROFILE",
            "symbol": self.symbol,
            "decision_id": self.decision_id,
            "cycle": self.cycle,
            "call_count": len(self.calls),
            "slow_call_threshold_ms": float(self.slow_call_threshold_ms or 0.0),
            "stage_totals_ms": self.stage_totals(),
            "top_slow_calls": self.top_calls(limit),
            "violations": self.violations(),
        }


@dataclass
class DecisionLatencyProfiler:
    """Dependency-free decision hot-path profiler with stage console trace hooks.

    v11_28_130 upgrade:
    - emits structured start/complete/slow/fail events through ``event_sink``;
    - maintains last/completed/failed/skipped stage context for timeout diagnostics;
    - can produce a non-empty partial summary while the worker is still running.
    """

    decision_id: str
    symbol: str
    mode: str
    warn_ms: float = 2000.0
    breach_ms: float = 8000.0
    stage_order: List[str] = field(default_factory=lambda: list(DEFAULT_STAGE_ORDER))
    event_sink: Optional[StageEventSink] = None
    console_trace_enabled: bool = False
    console_trace_level: str = "BASIC"
    stage_warn_threshold_ms: float = 750.0
    cycle: int | str | None = None
    _started: float = field(default_factory=time.perf_counter)
    _stage_started: Dict[str, float] = field(default_factory=dict)
    stage_timings_ms: Dict[str, float] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    completed_stages: List[str] = field(default_factory=list)
    skipped_stages: List[str] = field(default_factory=list)
    failed_stages: List[str] = field(default_factory=list)
    active_stage: str = "INIT"
    last_completed_stage: str = ""

    def _event(self, status: str, stage: str, **extra: Any) -> None:
        payload: Dict[str, Any] = {
            "status": status,
            "symbol": self.symbol,
            "decision_id": self.decision_id,
            "stage": str(stage),
            "active_stage": self.active_stage,
            "timestamp": datetime.now().isoformat(),
            "thread_id": threading.get_ident(),
        }
        if self.cycle is not None:
            payload["cycle"] = self.cycle
        payload.update({k: v for k, v in extra.items() if v is not None})
        if self.event_sink is not None:
            try:
                self.event_sink(payload)
            except Exception:
                pass
        if self.console_trace_enabled:
            try:
                # Keep console compact and safe. Never dump strategy/chain payloads here.
                print(json.dumps(payload, ensure_ascii=False), flush=True)
            except Exception:
                pass

    def start_stage(self, name: str) -> None:
        name = str(name)
        self.active_stage = name
        self._stage_started[name] = time.perf_counter()
        self._event("DECISION_PIPELINE_STAGE_STARTED", name)

    def stop_stage(self, name: str, *, result_status: str = "OK") -> None:
        name = str(name)
        started = self._stage_started.pop(name, None)
        if started is None:
            return
        elapsed = (time.perf_counter() - started) * 1000.0
        elapsed_ms = round(elapsed, 3)
        self.stage_timings_ms[name] = round(self.stage_timings_ms.get(name, 0.0) + elapsed, 3)
        failed = name in self.failed_stages
        terminal_status = "FAILED" if failed else str(result_status or "OK")
        if not failed and name not in self.completed_stages:
            self.completed_stages.append(name)
        if failed:
            self.last_failed_stage = name
        else:
            self.last_completed_stage = name
        slow = elapsed_ms >= float(self.stage_warn_threshold_ms or 0.0)
        self._event(
            "DECISION_PIPELINE_STAGE_COMPLETED",
            name,
            elapsed_ms=elapsed_ms,
            result_status=terminal_status,
            stage_terminal_status=terminal_status,
            exception_class=(self._stage_failure_payloads.get(name, {}) or {}).get("exception_class") if hasattr(self, "_stage_failure_payloads") else None,
            exception_message=(self._stage_failure_payloads.get(name, {}) or {}).get("exception_message") if hasattr(self, "_stage_failure_payloads") else None,
            exception_code=(self._stage_failure_payloads.get(name, {}) or {}).get("exception_code") if hasattr(self, "_stage_failure_payloads") else None,
            slow_stage_flag=slow,
        )
        if slow:
            self.warnings.append(f"Stage {name} took {elapsed_ms:.1f}ms")
            self._event("DECISION_PIPELINE_STAGE_SLOW", name, elapsed_ms=elapsed_ms, result_status=terminal_status)

    def fail_stage(self, name: str, reason: str) -> None:
        name = str(name)
        if name not in self.failed_stages:
            self.failed_stages.append(name)
        if not hasattr(self, "_stage_failure_payloads"):
            self._stage_failure_payloads = {}
        text = str(reason or "FAILED")
        exception_class = "UNKNOWN"
        if "ScanDeadlineExceeded" in text or "SCAN_DEADLINE_EXCEEDED" in text:
            exception_class = "ScanDeadlineExceeded"
        elif "NameError" in text:
            exception_class = "NameError"
        elif "ImportError" in text:
            exception_class = "ImportError"
        elif "AttributeError" in text:
            exception_class = "AttributeError"
        elif "TypeError" in text:
            exception_class = "TypeError"
        elif "ValueError" in text:
            exception_class = "ValueError"
        if exception_class == "ScanDeadlineExceeded":
            exception_code = "SCAN_DEADLINE_EXCEEDED"
        elif name == "event_context" and exception_class in {"NameError", "ImportError", "AttributeError", "TypeError", "ValueError"}:
            exception_code = "CODE_ERROR_EVENT_CONTEXT"
        else:
            exception_code = "STAGE_RUNTIME_EXCEPTION"
        self._stage_failure_payloads[name] = {"exception_class": exception_class, "exception_message": text, "exception_code": exception_code}
        self._event("DECISION_PIPELINE_STAGE_FAILED", name, reason=text, result_status="FAILED", stage_terminal_status="FAILED", exception_class=exception_class, exception_message=text, exception_code=exception_code)

    def skip_stage(self, name: str, reason: str) -> None:
        name = str(name)
        if name not in self.skipped_stages:
            self.skipped_stages.append(name)
        self.stage_timings_ms.setdefault(name, 0.0)
        self._event("DECISION_PIPELINE_STAGE_SKIPPED", name, reason=str(reason or "SKIPPED"))

    @contextmanager
    def stage(self, name: str) -> Iterator[None]:
        self.start_stage(name)
        try:
            yield
        except Exception as exc:
            self.fail_stage(name, repr(exc))
            raise
        finally:
            self.stop_stage(name)

    def mark(self, name: str, elapsed_ms: float) -> None:
        try:
            self.stage_timings_ms[str(name)] = round(float(elapsed_ms), 3)
        except Exception:
            self.stage_timings_ms[str(name)] = 0.0

    def from_existing(self, timings: Optional[Dict[str, float]], *, prefix: str = "") -> None:
        for k, v in (timings or {}).items():
            k_s = str(k)
            key = k_s if (prefix and k_s.startswith(prefix)) else (f"{prefix}{k_s}" if prefix else k_s)
            try:
                self.stage_timings_ms[key] = round(float(v), 3)
            except Exception:
                continue

    def partial_summary(self) -> Dict[str, Any]:
        stage_timings = dict(self.stage_timings_ms or {})
        # Record in-progress stage elapsed so timeout diagnostics are not empty.
        now = time.perf_counter()
        for stage, started in list(self._stage_started.items()):
            stage_timings.setdefault(f"{stage}_in_progress_ms", round((now - started) * 1000.0, 3))
        if not stage_timings:
            stage_timings["profiler_started_ms"] = round((now - self._started) * 1000.0, 3)
        slowest_stage, slowest_stage_ms = slowest_duration_stage(stage_timings)
        return {
            "decision_id": self.decision_id,
            "symbol": self.symbol,
            "active_stage": self.active_stage,
            "last_completed_stage": self.last_completed_stage,
            "completed_stages": list(self.completed_stages),
            "skipped_stages": list(self.skipped_stages),
            "failed_stages": list(self.failed_stages),
            "stage_timings_ms": stage_timings,
            "slowest_stage": slowest_stage,
            "slowest_stage_ms": slowest_stage_ms,
            "elapsed_ms": round((now - self._started) * 1000.0, 3),
        }

    def finish(self) -> DecisionLatencySummary:
        total_ms = round((time.perf_counter() - self._started) * 1000.0, 3)
        all_timings: Dict[str, float] = {}
        for s in self.stage_order:
            all_timings[s] = round(float(self.stage_timings_ms.get(s, 0.0)), 3)
        for k, v in self.stage_timings_ms.items():
            try:
                all_timings.setdefault(k, round(float(v), 3))
            except Exception:
                continue
        all_timings.setdefault("decision_pipeline_total_ms", total_ms)
        slowest_stage, slowest_stage_ms = slowest_duration_stage(all_timings)
        status = "OK"
        if total_ms >= self.breach_ms:
            status = "BREACH"
        elif total_ms >= self.warn_ms:
            status = "WARN"
        warnings = list(self.warnings)
        if status != "OK":
            warnings.append(f"Decision latency {total_ms:.1f}ms is {status}; slowest_stage={slowest_stage}")
        self._event(
            "DECISION_PIPELINE_COMPLETED",
            "DECISION_PIPELINE_TOTAL",
            total_ms=total_ms,
            slowest_stage=slowest_stage,
            slowest_stage_ms=slowest_stage_ms,
            sla_status=status,
        )
        return DecisionLatencySummary(total_decision_ms=total_ms, slowest_stage=slowest_stage, slowest_stage_ms=slowest_stage_ms, sla_status=status, stage_timings_ms=all_timings, warnings=warnings)
