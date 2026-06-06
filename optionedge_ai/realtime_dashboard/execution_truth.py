"""Execution Truth / Order Blotter data contract builder.

Phase 13 dashboard-only aggregation. This module reads already-published
execution, order lifecycle, broker reconciliation, trade and alert rows supplied
by ``RealtimeDashboardDataService``. It never imports broker SDKs, never places
orders, never sends notifications, and never recomputes trading decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable


class OrderLifecycleState(str, Enum):
    PLANNED = "PLANNED"
    SUBMITTED = "SUBMITTED"
    BROKER_ACKNOWLEDGED = "BROKER_ACKNOWLEDGED"
    EXCHANGE_ACCEPTED = "EXCHANGE_ACCEPTED"
    PARTIAL_FILL = "PARTIAL_FILL"
    FULL_FILL = "FULL_FILL"
    REJECTED = "REJECTED"
    CANCELLED = "CANCELLED"
    SL_PLACED = "SL_PLACED"
    TARGET_PLACED = "TARGET_PLACED"
    PROTECTION_VERIFIED = "PROTECTION_VERIFIED"
    PROTECTION_MISSING = "PROTECTION_MISSING"
    FILL_UNVERIFIED = "FILL_UNVERIFIED"
    BROKER_DESYNC = "BROKER_DESYNC"
    POSITION_MISMATCH = "POSITION_MISMATCH"
    CLOSED = "CLOSED"
    UNKNOWN = "UNKNOWN"


@dataclass(frozen=True)
class ExecutionTruthRow:
    trade_id: str = ""
    decision_id: str = ""
    order_id: str = ""
    broker_order_id: str = ""
    exchange_order_id: str = ""
    symbol: str = ""
    strategy: str = ""
    mode: str = ""
    order_state: str = OrderLifecycleState.UNKNOWN.value
    planned_time: str = ""
    submitted_time: str = ""
    broker_ack_time: str = ""
    exchange_timestamp: str = ""
    fill_time: str = ""
    cancel_time: str = ""
    reject_time: str = ""
    expected_price: Any = ""
    average_fill_price: Any = ""
    expected_slippage: Any = ""
    actual_slippage: Any = ""
    slippage_status: str = "SLIPPAGE_UNKNOWN"
    filled_quantity: Any = ""
    remaining_quantity: Any = ""
    partial_fill_status: str = ""
    protection_status: str = "UNKNOWN"
    sl_verified: Any = "UNKNOWN"
    target_verified: Any = "UNKNOWN"
    fill_verified: Any = "UNKNOWN"
    broker_position_synced: Any = "UNKNOWN"
    position_mismatch_status: str = "UNKNOWN"
    execution_truth_status: str = "EXECUTION_UNKNOWN"
    unsafe_reason: str = ""
    next_action: str = "WAIT_FOR_PUBLISHED_EXECUTION_TRUTH"

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class ExecutionTruthDataContract:
    selected_symbol: str = "ALL"
    summary: dict[str, Any] = field(default_factory=dict)
    safety_status: str = "EXECUTION_UNKNOWN"
    order_lifecycle: list[dict[str, Any]] = field(default_factory=list)
    fill_verification: list[dict[str, Any]] = field(default_factory=list)
    protection_verification: list[dict[str, Any]] = field(default_factory=list)
    broker_sync: list[dict[str, Any]] = field(default_factory=list)
    slippage: list[dict[str, Any]] = field(default_factory=list)
    open_execution_risks: list[dict[str, Any]] = field(default_factory=list)
    empty_state: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=dict)
    last_refresh_timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_symbol": self.selected_symbol,
            "summary": self.summary,
            "safety_status": self.safety_status,
            "order_lifecycle": self.order_lifecycle,
            "fill_verification": self.fill_verification,
            "protection_verification": self.protection_verification,
            "broker_sync": self.broker_sync,
            "slippage": self.slippage,
            "open_execution_risks": self.open_execution_risks,
            "empty_state": self.empty_state,
            "drilldown_links": self.drilldown_links,
            "safety_contract": self.safety_contract,
            "last_refresh_timestamp": self.last_refresh_timestamp,
        }


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", [], {}):
            return value
    return default


def _safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _safe_int(value: Any, default: int | None = None) -> int | None:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


def _boolish(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().upper()
    if text in {"1", "TRUE", "YES", "Y", "PASS", "PASSED", "VERIFIED", "SYNCED", "OK", "SAFE", "ARMED", "PRESENT"}:
        return True
    if text in {"0", "FALSE", "NO", "N", "FAIL", "FAILED", "MISSING", "UNVERIFIED", "DESYNC", "MISMATCH", "UNSAFE"}:
        return False
    return None


def _normalize_symbol(record: dict[str, Any]) -> str:
    direct = _first(record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if direct:
        return str(direct).upper()
    blob = " ".join(str(record.get(k, "")) for k in ("trade_id", "decision_id", "order_id", "message", "reason"))
    up = blob.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return ""


def _for_symbol(rows: Iterable[dict[str, Any]] | None, symbol: str | None) -> list[dict[str, Any]]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    target = str(symbol or "ALL").upper()
    if target in {"", "ALL"}:
        return normalized
    return [row for row in normalized if not _normalize_symbol(row) or _normalize_symbol(row) == target]


def _time_key(row: dict[str, Any]) -> str:
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("event_time"), row.get("submitted_time"), row.get("fill_time"), row.get("entry_time"), default=""))


def _by_key(rows: Iterable[dict[str, Any]], *keys: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = str(_first(*(row.get(k) for k in keys), default=""))
        if key:
            out.setdefault(key, []).append(row)
    return out


def normalize_order_lifecycle_state(row: dict[str, Any]) -> OrderLifecycleState:
    blob = " ".join(str(_first(row.get(k), default="")) for k in (
        "order_state", "state", "status", "execution_status", "lifecycle_state", "event_type", "action", "category", "message", "reason"
    )).upper()
    if any(x in blob for x in ("POSITION_MISMATCH", "POSITION MISMATCH")):
        return OrderLifecycleState.POSITION_MISMATCH
    if any(x in blob for x in ("BROKER_DESYNC", "BROKER DESYNC", "DESYNC")):
        return OrderLifecycleState.BROKER_DESYNC
    if any(x in blob for x in ("FILL_UNVERIFIED", "FILL UNVERIFIED")):
        return OrderLifecycleState.FILL_UNVERIFIED
    if any(x in blob for x in ("PROTECTION_MISSING", "PROTECTION MISSING")):
        return OrderLifecycleState.PROTECTION_MISSING
    if any(x in blob for x in ("PROTECTION_VERIFIED", "PROTECTION VERIFIED")):
        return OrderLifecycleState.PROTECTION_VERIFIED
    if any(x in blob for x in ("TARGET_PLACED", "TARGET PLACED")):
        return OrderLifecycleState.TARGET_PLACED
    if any(x in blob for x in ("SL_PLACED", "STOPLOSS_PLACED", "STOP_LOSS_PLACED", " SL PLACED")):
        return OrderLifecycleState.SL_PLACED
    if any(x in blob for x in ("PARTIAL_FILL", "PARTIAL FILL", "PARTIALLY_FILLED")):
        return OrderLifecycleState.PARTIAL_FILL
    if any(x in blob for x in ("FULL_FILL", "FULL FILL", "FILLED", "COMPLETE")) and "PARTIAL" not in blob:
        return OrderLifecycleState.FULL_FILL
    if any(x in blob for x in ("REJECTED", "REJECT")):
        return OrderLifecycleState.REJECTED
    if any(x in blob for x in ("CANCELLED", "CANCELED", "CANCEL")):
        return OrderLifecycleState.CANCELLED
    if any(x in blob for x in ("EXCHANGE_ACCEPTED", "EXCHANGE ACCEPTED")):
        return OrderLifecycleState.EXCHANGE_ACCEPTED
    if any(x in blob for x in ("BROKER_ACKNOWLEDGED", "BROKER ACK", "ACKNOWLEDGED", "ACK")):
        return OrderLifecycleState.BROKER_ACKNOWLEDGED
    if any(x in blob for x in ("SUBMITTED", "SENT")):
        return OrderLifecycleState.SUBMITTED
    if any(x in blob for x in ("PLANNED", "PLAN")):
        return OrderLifecycleState.PLANNED
    if any(x in blob for x in ("CLOSED", "EXITED")):
        return OrderLifecycleState.CLOSED
    return OrderLifecycleState.UNKNOWN


def classify_slippage(expected: Any, actual: Any, row: dict[str, Any] | None = None) -> str:
    row = row or {}
    explicit = str(_first(row.get("slippage_status"), row.get("execution_quality_status"), default="")).upper()
    if explicit in {"SLIPPAGE_OK", "SLIPPAGE_WARN", "SLIPPAGE_BREACH", "SLIPPAGE_UNKNOWN"}:
        return explicit
    actual_f = _safe_float(actual)
    expected_f = _safe_float(expected)
    if actual_f is None:
        return "SLIPPAGE_UNKNOWN"
    reference = abs(expected_f or 0.0)
    # If expected slippage is not provided, classify absolute points conservatively.
    if reference <= 0:
        if abs(actual_f) <= 0.5:
            return "SLIPPAGE_OK"
        if abs(actual_f) <= 1.5:
            return "SLIPPAGE_WARN"
        return "SLIPPAGE_BREACH"
    ratio = abs(actual_f) / max(reference, 0.01)
    if ratio <= 1.0:
        return "SLIPPAGE_OK"
    if ratio <= 2.0:
        return "SLIPPAGE_WARN"
    return "SLIPPAGE_BREACH"


def classify_execution_truth(
    *,
    state: OrderLifecycleState,
    remaining_quantity: Any = "",
    fill_verified: Any = "UNKNOWN",
    protection_status: Any = "UNKNOWN",
    broker_position_synced: Any = "UNKNOWN",
    position_mismatch_status: Any = "UNKNOWN",
    timestamp: str = "",
) -> tuple[str, str, str]:
    remaining = _safe_int(remaining_quantity, 0) or 0
    fill_ok = _boolish(fill_verified)
    protection_ok = _boolish(protection_status)
    broker_ok = _boolish(broker_position_synced)
    mismatch = str(position_mismatch_status or "").upper() in {"MISMATCH", "POSITION_MISMATCH", "YES", "TRUE", "UNSAFE_POSITION_MISMATCH"}

    if mismatch or state == OrderLifecycleState.POSITION_MISMATCH:
        return "UNSAFE_POSITION_MISMATCH", "Position mismatch reported by published reconciliation rows.", "RUN_BROKER_RECONCILIATION_AND_BLOCK_NEW_TRADES"
    if broker_ok is False or state == OrderLifecycleState.BROKER_DESYNC:
        return "UNSAFE_BROKER_DESYNC", "Broker/internal position sync is unsafe.", "SYNC_WITH_BROKER_BEFORE_NEW_ORDERS"
    if fill_ok is False or state == OrderLifecycleState.FILL_UNVERIFIED:
        return "UNSAFE_FILL_UNVERIFIED", "Fill verification is missing or failed.", "VERIFY_FILL_OR_BLOCK_POSITION_MANAGEMENT"
    if protection_ok is False or str(protection_status).upper() in {"MISSING", "NO", "FALSE"} or state == OrderLifecycleState.PROTECTION_MISSING:
        return "UNSAFE_PROTECTION_MISSING", "SL/target/protection is missing or unverified.", "VERIFY_OR_PLACE_PROTECTION_BEFORE_CONTINUING"
    if state == OrderLifecycleState.PARTIAL_FILL or remaining > 0:
        return "EXECUTION_PARTIAL", "Partial fill or remaining quantity exists.", "MONITOR_REMAINING_QTY_OR_CANCEL_RESIDUAL"
    if state in {OrderLifecycleState.REJECTED, OrderLifecycleState.CANCELLED}:
        return "EXECUTION_FAILED", "Order was rejected or cancelled.", "REVIEW_REJECT_REASON_AND_DO_NOT_RETRY_BLINDLY"
    if state == OrderLifecycleState.FULL_FILL and protection_ok is True and broker_ok is True:
        return "EXECUTION_SAFE", "Full fill, protection verified and broker synced.", "FOLLOW_POSITION_RISK_AND_EXIT_PLAN"
    if state == OrderLifecycleState.UNKNOWN:
        return "EXECUTION_UNKNOWN", "Missing order lifecycle state in published rows.", "WAIT_FOR_ORDER_LIFECYCLE_TRUTH"
    return "EXECUTION_STALE" if timestamp == "STALE" else "EXECUTION_UNKNOWN", "Execution truth is incomplete.", "OPEN_EXECUTION_TRUTH_DRILLDOWN"


class ExecutionTruthBuilder:
    """Builds the Phase 13 execution truth contract from published rows only."""

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        mode: str | None = None,
        executions: list[dict[str, Any]] | None = None,
        lifecycle_rows: list[dict[str, Any]] | None = None,
        broker_reconciliation: list[dict[str, Any]] | None = None,
        open_positions: list[dict[str, Any]] | None = None,
        closed_trades: list[dict[str, Any]] | None = None,
        smart_execution: list[dict[str, Any]] | None = None,
        execution_quality: list[dict[str, Any]] | None = None,
        position_state: list[dict[str, Any]] | None = None,
        alerts: list[dict[str, Any]] | None = None,
    ) -> ExecutionTruthDataContract:
        symbol = str(selected_symbol or "ALL").upper()
        all_rows = []
        for source in (executions, lifecycle_rows, smart_execution, execution_quality, open_positions, closed_trades, position_state, broker_reconciliation, alerts):
            all_rows.extend(_for_symbol(source, symbol))
        # Keep recent rows and deterministic ordering; each source remains published-log only.
        normalized_rows = sorted([r for r in all_rows if isinstance(r, dict)], key=_time_key)[-500:]

        broker_by_trade = _by_key(_for_symbol(broker_reconciliation, symbol), "trade_id", "position_id", "order_id")
        position_by_trade = _by_key(_for_symbol(open_positions, symbol) + _for_symbol(position_state, symbol), "trade_id", "position_id")
        quality_by_order = _by_key(_for_symbol(execution_quality, symbol) + _for_symbol(smart_execution, symbol), "order_id", "broker_order_id", "trade_id")

        rows: list[ExecutionTruthRow] = []
        for raw in normalized_rows:
            trade_id = str(_first(raw.get("trade_id"), raw.get("position_id"), default=""))
            order_id = str(_first(raw.get("order_id"), raw.get("client_order_id"), raw.get("broker_order_id"), default=""))
            related: list[dict[str, Any]] = []
            if trade_id:
                related.extend(broker_by_trade.get(trade_id, []))
                related.extend(position_by_trade.get(trade_id, []))
                related.extend(quality_by_order.get(trade_id, []))
            if order_id:
                related.extend(quality_by_order.get(order_id, []))
            latest_related = sorted(related, key=_time_key)[-1] if related else {}
            merged = {**latest_related, **raw}
            state = normalize_order_lifecycle_state(merged)
            expected_slippage = _first(merged.get("expected_slippage"), merged.get("max_slippage"), merged.get("slippage_budget"), default="")
            actual_slippage = _first(merged.get("actual_slippage"), merged.get("slippage"), merged.get("slippage_points"), default="")
            slippage_status = classify_slippage(expected_slippage, actual_slippage, merged)
            filled_qty = _first(merged.get("filled_quantity"), merged.get("filled_qty"), merged.get("quantity_filled"), default="")
            remaining_qty = _first(merged.get("remaining_quantity"), merged.get("remaining_qty"), merged.get("pending_quantity"), default="")
            protection_status = _first(merged.get("protection_status"), merged.get("protection_verified"), merged.get("sl_verified"), default="UNKNOWN")
            fill_verified = _first(merged.get("fill_verified"), merged.get("fill_verification_status"), default="UNKNOWN")
            broker_synced = _first(merged.get("broker_position_synced"), merged.get("broker_sync_status"), merged.get("status"), default="UNKNOWN")
            mismatch = _first(merged.get("position_mismatch_status"), merged.get("mismatch_status"), default="UNKNOWN")
            truth_status, unsafe_reason, next_action = classify_execution_truth(
                state=state,
                remaining_quantity=remaining_qty,
                fill_verified=fill_verified,
                protection_status=protection_status,
                broker_position_synced=broker_synced,
                position_mismatch_status=mismatch,
            )
            row = ExecutionTruthRow(
                trade_id=trade_id,
                decision_id=str(_first(merged.get("decision_id"), default="")),
                order_id=order_id,
                broker_order_id=str(_first(merged.get("broker_order_id"), default="")),
                exchange_order_id=str(_first(merged.get("exchange_order_id"), default="")),
                symbol=_normalize_symbol(merged) or symbol,
                strategy=str(_first(merged.get("strategy"), merged.get("selected_strategy"), default="")),
                mode=str(_first(merged.get("mode"), merged.get("execution_mode"), default=mode or "")),
                order_state=state.value,
                planned_time=str(_first(merged.get("planned_time"), merged.get("created_at"), default="")),
                submitted_time=str(_first(merged.get("submitted_time"), merged.get("order_submitted_at"), default="")),
                broker_ack_time=str(_first(merged.get("broker_ack_time"), merged.get("ack_time"), default="")),
                exchange_timestamp=str(_first(merged.get("exchange_timestamp"), default="")),
                fill_time=str(_first(merged.get("fill_time"), merged.get("filled_at"), default="")),
                cancel_time=str(_first(merged.get("cancel_time"), merged.get("cancelled_at"), default="")),
                reject_time=str(_first(merged.get("reject_time"), merged.get("rejected_at"), default="")),
                expected_price=_first(merged.get("expected_price"), merged.get("planned_price"), merged.get("limit_price"), default=""),
                average_fill_price=_first(merged.get("average_fill_price"), merged.get("avg_fill_price"), merged.get("fill_price"), default=""),
                expected_slippage=expected_slippage,
                actual_slippage=actual_slippage,
                slippage_status=slippage_status,
                filled_quantity=filled_qty,
                remaining_quantity=remaining_qty,
                partial_fill_status="PARTIAL" if state == OrderLifecycleState.PARTIAL_FILL or (_safe_int(remaining_qty, 0) or 0) > 0 else "NONE",
                protection_status=str(protection_status),
                sl_verified=_first(merged.get("sl_verified"), default="UNKNOWN"),
                target_verified=_first(merged.get("target_verified"), default="UNKNOWN"),
                fill_verified=fill_verified,
                broker_position_synced=broker_synced,
                position_mismatch_status=str(mismatch),
                execution_truth_status=truth_status,
                unsafe_reason=unsafe_reason if truth_status.startswith("UNSAFE") or truth_status in {"EXECUTION_UNKNOWN", "EXECUTION_FAILED"} else "",
                next_action=next_action,
            )
            rows.append(row)

        # Deduplicate gently by order/trade/state while preserving last published truth.
        dedup: dict[tuple[str, str, str], ExecutionTruthRow] = {}
        for row in rows:
            key = (row.trade_id or row.decision_id or row.order_id, row.order_id or row.broker_order_id, row.order_state)
            dedup[key] = row
        rows = list(dedup.values())[-300:]
        order_rows = [r.to_dict() for r in rows]
        fill_rows = [r.to_dict() for r in rows if str(r.fill_verified).upper() not in {"", "UNKNOWN"} or r.execution_truth_status == "UNSAFE_FILL_UNVERIFIED"]
        protection_rows = [r.to_dict() for r in rows if str(r.protection_status).upper() not in {"", "UNKNOWN"} or "PROTECTION" in r.execution_truth_status]
        broker_rows = [r.to_dict() for r in rows if str(r.broker_position_synced).upper() not in {"", "UNKNOWN"} or "BROKER" in r.execution_truth_status or "POSITION" in r.execution_truth_status]
        slippage_rows = [r.to_dict() for r in rows if r.slippage_status != "SLIPPAGE_UNKNOWN" or r.actual_slippage not in ("", None)]
        risks = [r.to_dict() for r in rows if r.execution_truth_status.startswith("UNSAFE") or r.execution_truth_status in {"EXECUTION_FAILED", "EXECUTION_PARTIAL", "EXECUTION_UNKNOWN", "EXECUTION_STALE"}]

        state_counts: dict[str, int] = {}
        truth_counts: dict[str, int] = {}
        for row in rows:
            state_counts[row.order_state] = state_counts.get(row.order_state, 0) + 1
            truth_counts[row.execution_truth_status] = truth_counts.get(row.execution_truth_status, 0) + 1
        safety_status = "NO_EXECUTION_ROWS" if not rows else ("EXECUTION_UNSAFE" if risks else "EXECUTION_SAFE")
        summary = {
            "planned_count": state_counts.get("PLANNED", 0),
            "submitted_count": state_counts.get("SUBMITTED", 0) + state_counts.get("BROKER_ACKNOWLEDGED", 0) + state_counts.get("EXCHANGE_ACCEPTED", 0),
            "fill_count": state_counts.get("FULL_FILL", 0) + state_counts.get("PARTIAL_FILL", 0),
            "reject_count": state_counts.get("REJECTED", 0),
            "cancel_count": state_counts.get("CANCELLED", 0),
            "unsafe_execution_count": len([r for r in rows if r.execution_truth_status.startswith("UNSAFE")]),
            "partial_execution_count": truth_counts.get("EXECUTION_PARTIAL", 0),
            "execution_failed_count": truth_counts.get("EXECUTION_FAILED", 0),
            "total_rows": len(rows),
            "truth_counts": truth_counts,
            "state_counts": state_counts,
        }
        empty_state = {
            "is_empty": not bool(rows),
            "safe_state": "NO_EXECUTION_ROWS",
            "message": "No published execution/order lifecycle rows found for the selected filters.",
            "how_generated": "Rows appear after a candidate reaches execution planning/submission/fill/reconciliation stages.",
            "fake_zeros": False,
        }
        safety_contract = {
            "read_published_rows_only": True,
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "decision_recompute_from_dashboard": False,
            "dashboard_order_submit": False,
            "fake_dummy_values": False,
        }
        return ExecutionTruthDataContract(
            selected_symbol=symbol,
            summary=summary,
            safety_status=safety_status,
            order_lifecycle=order_rows,
            fill_verification=fill_rows,
            protection_verification=protection_rows,
            broker_sync=broker_rows,
            slippage=slippage_rows,
            open_execution_risks=risks,
            empty_state=empty_state,
            drilldown_links=[{"label": "Alert Center", "page_id": "alertcenter", "description": "Review execution/risk alerts and siren eligibility."}],
            safety_contract=safety_contract,
            last_refresh_timestamp=_now_iso(),
        )


def build_execution_truth(**kwargs: Any) -> ExecutionTruthDataContract:
    return ExecutionTruthBuilder().build(**kwargs)
