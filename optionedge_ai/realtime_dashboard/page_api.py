from __future__ import annotations

import json
import time
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Callable, Iterable

from optionedge_ai.realtime_dashboard.page_registry import get_page_definition, get_registered_dashboard_pages


@dataclass(frozen=True)
class DashboardPageApiDefinition:
    page_id: str
    api_path: str
    data_contract_key: str
    supports_selected_symbol: bool = True
    default_row_limit: int = 250
    max_row_limit: int = 1000
    lazy_load_enabled: bool = True
    refresh_policy: str = "on_page_visible_or_manual_refresh"
    safety_contract: dict[str, bool | str] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class DashboardLatencyRecord:
    request_start: str
    request_end: str
    duration_ms: float
    page_id: str
    payload_size_bytes: int
    row_count: int
    source_cache_hit: bool
    slow_warning: bool
    slow_reason: str
    generated_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class DashboardLatencyProfiler:
    """Small in-memory profiler for page-specific dashboard APIs.

    It intentionally records only API metadata. It does not inspect broker/Kite,
    does not recompute decisions, and does not mutate trading runtime state.
    """

    def __init__(self, max_records: int = 300, warn_ms: float = 1500.0, red_ms: float = 5000.0) -> None:
        self.max_records = max(25, int(max_records))
        self.warn_ms = float(warn_ms)
        self.red_ms = float(red_ms)
        self._records: list[DashboardLatencyRecord] = []

    def measure(
        self,
        page_id: str,
        builder: Callable[[], dict[str, Any]],
        *,
        source_cache_hit: bool = False,
    ) -> tuple[dict[str, Any], DashboardLatencyRecord]:
        start_dt = datetime.now().isoformat(timespec="milliseconds")
        start = time.perf_counter()
        payload = builder()
        end = time.perf_counter()
        end_dt = datetime.now().isoformat(timespec="milliseconds")
        payload_size = len(json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8"))
        row_count = count_payload_rows(payload)
        duration_ms = round((end - start) * 1000.0, 3)
        slow_warning = duration_ms > self.warn_ms
        if duration_ms > self.red_ms:
            slow_reason = "PAGE_API_RED_SLOW"
        elif slow_warning:
            slow_reason = "PAGE_API_WARN_SLOW"
        else:
            slow_reason = "OK"
        record = DashboardLatencyRecord(
            request_start=start_dt,
            request_end=end_dt,
            duration_ms=duration_ms,
            page_id=page_id,
            payload_size_bytes=payload_size,
            row_count=row_count,
            source_cache_hit=bool(source_cache_hit),
            slow_warning=bool(slow_warning),
            slow_reason=slow_reason,
            generated_at=end_dt,
        )
        self.record(record)
        return payload, record

    def record(self, record: DashboardLatencyRecord) -> None:
        self._records.append(record)
        if len(self._records) > self.max_records:
            del self._records[: len(self._records) - self.max_records]

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        return [r.to_dict() for r in self._records[-max(1, int(limit)):]]

    def performance_payload(self) -> dict[str, Any]:
        rows = self.recent(200)
        slow = [r for r in rows if r.get("slow_warning")]
        by_page: dict[str, dict[str, Any]] = {}
        for row in rows:
            page = str(row.get("page_id") or "UNKNOWN")
            item = by_page.setdefault(page, {"page_id": page, "calls": 0, "max_duration_ms": 0.0, "last_duration_ms": 0.0, "max_payload_size_bytes": 0, "last_row_count": 0})
            item["calls"] += 1
            item["last_duration_ms"] = row.get("duration_ms", 0.0)
            item["max_duration_ms"] = max(float(item["max_duration_ms"]), float(row.get("duration_ms", 0.0)))
            item["max_payload_size_bytes"] = max(int(item["max_payload_size_bytes"]), int(row.get("payload_size_bytes", 0)))
            item["last_row_count"] = row.get("row_count", 0)
        return {
            "status": "OK",
            "dashboard_behavior": "PAGE_API_LATENCY_PROFILER_READ_ONLY",
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "recent_page_api_latency": rows,
            "slow_pages": slow,
            "page_summary": list(by_page.values()),
            "payload_size_summary": {
                "max_payload_size_bytes": max([int(r.get("payload_size_bytes", 0)) for r in rows], default=0),
                "total_payload_size_bytes": sum(int(r.get("payload_size_bytes", 0)) for r in rows),
            },
            "row_count_summary": {
                "max_row_count": max([int(r.get("row_count", 0)) for r in rows], default=0),
                "total_rows_returned": sum(int(r.get("row_count", 0)) for r in rows),
            },
            "safe_recommendations": [
                "Use page-specific APIs for registry-backed pages instead of refreshing the full dashboard payload for every interaction.",
                "Keep heavy backtest/replay work as explicit jobs with progress; do not trigger from page visibility.",
                "Clamp table rows and use drilldowns/exports for large historical datasets.",
            ],
        }


SAFETY_CONTRACT: dict[str, bool | str] = {
    "broker_kite_call": False,
    "telegram_api_call": False,
    "order_api_call": False,
    "decision_recompute_from_dashboard": False,
    "runtime_start_from_dashboard": False,
    "config_apply_from_page_api": False,
    "missing_data_policy": "SHOW_EMPTY_STATE_OR_WARNING",
}


def _default_limits(page_id: str) -> tuple[int, int]:
    if page_id in {"decisiontruth", "executiontruth", "positionrisk", "optionchainpro", "strategyscenario", "backtestreplaytrust", "alertcenter", "zoneoiflow"}:
        return 500, 2000
    if page_id in {"configgovernance", "runtimecontrol", "userrights", "dashboardguide", "productionreadiness"}:
        return 150, 600
    if page_id in {"papermarketvalidation"}:
        return 500, 2000
    return 200, 1000


def get_dashboard_page_api_registry() -> dict[str, DashboardPageApiDefinition]:
    registry: dict[str, DashboardPageApiDefinition] = {}
    for page in get_registered_dashboard_pages():
        default_limit, max_limit = _default_limits(page.page_id)
        registry[page.page_id] = DashboardPageApiDefinition(
            page_id=page.page_id,
            api_path=f"/api/dashboard/page/{page.page_id}",
            data_contract_key=page.data_contract_key,
            supports_selected_symbol=page.supports_selected_symbol,
            default_row_limit=default_limit,
            max_row_limit=max_limit,
            lazy_load_enabled=True,
            refresh_policy="on_visible_or_manual_refresh",
            safety_contract=dict(SAFETY_CONTRACT),
        )
    return registry


def get_dashboard_page_api_definition(page_id: str) -> DashboardPageApiDefinition | None:
    return get_dashboard_page_api_registry().get(str(page_id or "").strip().lower())


def lazy_loading_metadata() -> dict[str, Any]:
    return {
        page_id: {
            "api_path": definition.api_path,
            "data_contract_key": definition.data_contract_key,
            "supports_selected_symbol": definition.supports_selected_symbol,
            "default_row_limit": definition.default_row_limit,
            "max_row_limit": definition.max_row_limit,
            "lazy_load_enabled": definition.lazy_load_enabled,
            "refresh_policy": definition.refresh_policy,
            "safety_contract": definition.safety_contract,
        }
        for page_id, definition in get_dashboard_page_api_registry().items()
    }


def clamp_limit(requested: int | str | None, definition: DashboardPageApiDefinition) -> tuple[int, bool]:
    try:
        value = int(requested) if requested not in (None, "") else int(definition.default_row_limit)
    except Exception:
        value = int(definition.default_row_limit)
    if value < 1:
        return int(definition.default_row_limit), True
    if value > int(definition.max_row_limit):
        return int(definition.max_row_limit), True
    return value, False


def count_payload_rows(value: Any) -> int:
    if isinstance(value, list):
        if all(isinstance(x, dict) for x in value):
            return len(value)
        return sum(count_payload_rows(x) for x in value)
    if isinstance(value, dict):
        return sum(count_payload_rows(v) for v in value.values())
    return 0


def _limit_rows_recursive(value: Any, limit: int, stats: dict[str, int | bool]) -> Any:
    if isinstance(value, list):
        total = len(value) if all(isinstance(x, dict) for x in value) else 0
        if total:
            stats["total_rows_before_limit"] = int(stats.get("total_rows_before_limit", 0)) + total
            limited = value[:limit]
            stats["rendered_rows"] = int(stats.get("rendered_rows", 0)) + len(limited)
            if total > len(limited):
                stats["truncated"] = True
            return [_limit_rows_recursive(x, limit, stats) for x in limited]
        return [_limit_rows_recursive(x, limit, stats) for x in value]
    if isinstance(value, dict):
        return {k: _limit_rows_recursive(v, limit, stats) for k, v in value.items()}
    return value


def build_page_payload_envelope(
    *,
    page_id: str,
    payload: dict[str, Any],
    selected_symbol: str | None,
    mode: str | None,
    start: str | None,
    end: str | None,
    requested_limit: int | str | None,
    profiler_record: DashboardLatencyRecord | None = None,
) -> dict[str, Any]:
    definition = get_dashboard_page_api_definition(page_id)
    if definition is None:
        return {
            "status": "ERROR",
            "page_id": page_id,
            "error": "PAGE_NOT_REGISTERED",
            "data_contract_key": "",
            "source_manifest": {
                "status": "ERROR",
                "page_id": page_id,
                "data_status": "PAGE_NOT_REGISTERED",
                "rows_read": 0,
                "rows_returned": 0,
                "missing_categories": [],
                "optional_missing_categories": [],
            },
            "rows_read": 0,
            "rows_returned": 0,
            "missing_categories": [],
            "optional_missing_categories": [],
            "data_status": "PAGE_NOT_REGISTERED",
            "render_diagnostic": {"status": "PAGE_NOT_REGISTERED"},
            "safety_contract": dict(SAFETY_CONTRACT),
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "dashboard_full_payload_call": False,
        }
    limit, clamped = clamp_limit(requested_limit, definition)
    stats: dict[str, int | bool] = {"total_rows_before_limit": 0, "rendered_rows": 0, "truncated": False}
    limited_payload = _limit_rows_recursive(deepcopy(payload or {}), limit, stats)
    row_count = count_payload_rows(limited_payload)
    payload_size = len(json.dumps(limited_payload, ensure_ascii=False, default=str).encode("utf-8"))
    empty_state = {
        "is_empty": row_count == 0 and not bool(limited_payload),
        "message": "No published rows are available for this page and filter. The dashboard does not generate fake values.",
        "safe_state": "DATA_MISSING",
    }
    latency = profiler_record.to_dict() if profiler_record else {}
    source_manifest = limited_payload.get("source_manifest") if isinstance(limited_payload, dict) else {}
    if not isinstance(source_manifest, dict):
        source_manifest = {}
    return {
        "status": "OK",
        "page_id": definition.page_id,
        "data_contract_key": definition.data_contract_key,
        "payload": limited_payload,
        "source_manifest": source_manifest,
        "rows_read": int(source_manifest.get("rows_read", 0) or 0),
        "rows_returned": int(source_manifest.get("rows_returned", row_count) or 0),
        "missing_categories": list(source_manifest.get("missing_categories") or []),
        "optional_missing_categories": list(source_manifest.get("optional_missing_categories") or []),
        "data_status": source_manifest.get("data_status") or empty_state["safe_state"],
        "row_count": row_count,
        "payload_size_bytes": payload_size,
        "latency": latency,
        "selected_symbol": selected_symbol or "ALL",
        "mode": mode or "ALL",
        "date": start or "",
        "start": start or "",
        "end": end or start or "",
        "safety_contract": dict(definition.safety_contract),
        "empty_state": empty_state,
        "row_limit": {
            "requested_limit": requested_limit,
            "effective_limit": limit,
            "clamped": bool(clamped),
            "default_row_limit": definition.default_row_limit,
            "max_row_limit": definition.max_row_limit,
            "truncated": bool(stats.get("truncated")),
            "total_rows_before_limit": int(stats.get("total_rows_before_limit", 0)),
            "rendered_rows": int(stats.get("rendered_rows", 0)),
        },
        "next_refresh_hint": definition.refresh_policy,
    }
