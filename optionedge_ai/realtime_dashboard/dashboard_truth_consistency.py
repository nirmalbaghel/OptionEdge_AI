from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any, Dict, Iterable, List, Mapping, Optional


_NOT_AVAILABLE = "NOT_AVAILABLE"
_NOT_EVALUATED = "NOT_EVALUATED"


def _safe_dict(value: Any) -> Dict[str, Any]:
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "to_dict"):
        try:
            d = value.to_dict()
            return dict(d) if isinstance(d, dict) else {}
        except Exception:
            return {}
    if hasattr(value, "__dict__"):
        try:
            return dict(value.__dict__)
        except Exception:
            return {}
    if isinstance(value, str) and value.strip().startswith(("{", "[")):
        try:
            parsed = json.loads(value)
            return dict(parsed) if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def _first(*values: Any, default: Any = _NOT_AVAILABLE) -> Any:
    for value in values:
        if value not in (None, "", "None", "null", "nan", "NaN"):
            return value
    return default


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"true", "1", "yes", "y"}


def _safe_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


def _display_strategy(value: Any) -> str:
    text = str(value or "").strip()
    if not text or text.lower() in {"none", "null", "nan"}:
        return "Blocked before strategy selection"
    return text


def _capital_display(record: Mapping[str, Any]) -> tuple[Any, str]:
    risk_status = str(_first(record.get("risk_evaluation_status"), record.get("risk_status"), record.get("risk.status"), default="")).upper().replace(" ", "_")
    if risk_status in {_NOT_EVALUATED, "NOT_EVALUATED", "RISK_NOT_EVALUATED", "SKIPPED_NOT_EVALUATED"}:
        return _NOT_EVALUATED, _NOT_EVALUATED
    value = _first(record.get("capital_available_display"), record.get("capital_available"), record.get("available_capital"), default=_NOT_AVAILABLE)
    if str(value) in {"0", "0.0"} and risk_status in {_NOT_EVALUATED, "NOT_EVALUATED", "RISK_NOT_EVALUATED", "SKIPPED_NOT_EVALUATED"}:
        return _NOT_EVALUATED, _NOT_EVALUATED
    return value, "ACTUAL_OR_REPORTED"


@dataclass(frozen=True)
class DashboardTruthRow:
    decision_id: str = _NOT_AVAILABLE
    symbol: str = _NOT_AVAILABLE
    decision_reason_code: str = _NOT_AVAILABLE
    decision_status: str = _NOT_AVAILABLE
    primary_reject_reason: str = _NOT_AVAILABLE
    normalized_reason: str = _NOT_AVAILABLE
    rejection_stage: str = _NOT_AVAILABLE
    scan_health_status: str = _NOT_AVAILABLE
    sla_status: str = _NOT_AVAILABLE
    elapsed_breached: bool = False
    watchdog_triggered: bool = False
    timeout_breach_source: str = "NONE"
    timeout_root_cause: str = _NOT_AVAILABLE
    true_longest_stage: str = _NOT_AVAILABLE
    data_truth_status: str = _NOT_AVAILABLE
    depth_truth_status: str = _NOT_AVAILABLE
    full_chain_health: str = _NOT_AVAILABLE
    atm_band_health: str = _NOT_AVAILABLE
    selected_leg_health: str = _NOT_AVAILABLE
    missing_depth_row_count: int = 0
    missing_depth_sample: Any = field(default_factory=list)
    entry_timing_status: str = _NOT_AVAILABLE
    available_timeframes: Any = field(default_factory=list)
    missing_timeframes: Any = field(default_factory=list)
    skipped_timeframes: Any = field(default_factory=list)
    trade_permission_impact: str = _NOT_AVAILABLE
    expiry_universe_status: str = _NOT_AVAILABLE
    selected_expiry: str = _NOT_AVAILABLE
    available_expiries: Any = field(default_factory=list)
    external_context_freshness_status: str = _NOT_AVAILABLE
    context_data_date: str = _NOT_AVAILABLE
    market_date: str = _NOT_AVAILABLE
    is_intraday_live: Any = _NOT_AVAILABLE
    analysis_mode: str = _NOT_AVAILABLE
    deep_matrix_status: str = _NOT_AVAILABLE
    ai_shadow_status: str = _NOT_AVAILABLE
    execution_decision_basis: str = _NOT_AVAILABLE
    selected_strategy_display: str = "Blocked before strategy selection"
    risk_evaluation_status: str = _NOT_AVAILABLE
    capital_available_display: Any = _NOT_AVAILABLE
    capital_truth_status: str = _NOT_AVAILABLE
    observability_status: str = _NOT_AVAILABLE
    post_decision_event_status: str = _NOT_AVAILABLE
    schema_version: str = "v11_28_142"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class DashboardTruthConsistencyAdapter:
    """Dashboard/report/export projection for already-published truth payloads.

    This adapter never recomputes trading decisions and never fabricates healthy
    values.  Missing fields from older logs degrade to NOT_AVAILABLE or
    NOT_EVALUATED so dashboard/report truth cannot diverge from DecisionTruth and
    ScanHealthTruth.
    """

    @staticmethod
    def normalize_record(record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record or {})
        decision_truth = _safe_dict(_first(r.get("decision_truth"), r.get("decisionTruth"), default={}))
        scan_health = _safe_dict(_first(r.get("scan_health_truth"), r.get("scanHealthTruth"), default={}))
        entry = _safe_dict(_first(r.get("entry_timing_truth"), r.get("mtf_availability_truth"), default={}))
        expiry = _safe_dict(_first(r.get("expiry_universe_truth"), default={}))
        context = _safe_dict(_first(r.get("context_freshness_truth"), r.get("external_context_freshness_truth"), default={}))
        basis = _safe_dict(_first(r.get("decision_basis_truth"), default={}))
        option_chain = _safe_dict(_first(r.get("option_chain_depth_truth"), r.get("option_chain_gate"), default={}))

        selected_display = _display_strategy(_first(r.get("selected_strategy_display"), r.get("selected_strategy"), decision_truth.get("selected_strategy"), default=""))
        capital_available_display, capital_truth_status = _capital_display(r)
        risk_status = str(_first(r.get("risk_evaluation_status"), r.get("risk_status"), default=_NOT_AVAILABLE))

        row = DashboardTruthRow(
            decision_id=str(_first(decision_truth.get("decision_id"), scan_health.get("decision_id"), r.get("decision_id"), default=_NOT_AVAILABLE)),
            symbol=str(_first(decision_truth.get("symbol"), scan_health.get("symbol"), r.get("symbol"), r.get("instrument"), default=_NOT_AVAILABLE)),
            decision_reason_code=str(_first(decision_truth.get("trading_reason_code"), r.get("decision_reason_code"), r.get("normalized_reason"), r.get("primary_reject_reason"), default=_NOT_AVAILABLE)),
            decision_status=str(_first(decision_truth.get("decision_status"), r.get("decision_status"), r.get("status"), default=_NOT_AVAILABLE)),
            primary_reject_reason=str(_first(decision_truth.get("primary_reject_reason"), r.get("primary_reject_reason"), default=_NOT_AVAILABLE)),
            normalized_reason=str(_first(r.get("normalized_reason"), decision_truth.get("trading_reason_code"), default=_NOT_AVAILABLE)),
            rejection_stage=str(_first(decision_truth.get("rejection_stage"), r.get("rejection_stage"), default=_NOT_AVAILABLE)),
            scan_health_status=str(_first(r.get("scan_health_status"), scan_health.get("sla_status"), default=_NOT_AVAILABLE)),
            sla_status=str(_first(scan_health.get("sla_status"), r.get("sla_status"), default=_NOT_AVAILABLE)),
            elapsed_breached=_as_bool(_first(scan_health.get("elapsed_breached"), r.get("elapsed_breached"), default=False)),
            watchdog_triggered=_as_bool(_first(scan_health.get("watchdog_triggered"), r.get("watchdog_triggered"), default=False)),
            timeout_breach_source=str(_first(scan_health.get("timeout_breach_source"), r.get("timeout_breach_source"), default="NONE")),
            timeout_root_cause=str(_first(scan_health.get("timeout_root_cause"), r.get("timeout_root_cause"), default=_NOT_AVAILABLE)),
            true_longest_stage=str(_first(scan_health.get("true_longest_stage"), r.get("true_longest_stage"), r.get("slowest_stage"), default=_NOT_AVAILABLE)),
            data_truth_status=str(_first(decision_truth.get("data_truth_status"), r.get("data_truth_status"), default=_NOT_AVAILABLE)),
            depth_truth_status=str(_first(option_chain.get("depth_truth_status"), r.get("depth_truth_status"), r.get("gate_status"), default=_NOT_AVAILABLE)),
            full_chain_health=str(_first(option_chain.get("full_chain_health"), r.get("full_chain_health"), default=_NOT_AVAILABLE)),
            atm_band_health=str(_first(option_chain.get("atm_band_health"), r.get("atm_band_health"), default=_NOT_AVAILABLE)),
            selected_leg_health=str(_first(option_chain.get("selected_leg_health"), r.get("selected_leg_health"), default=_NOT_AVAILABLE)),
            missing_depth_row_count=_safe_int(_first(option_chain.get("missing_depth_row_count"), r.get("missing_depth_row_count"), default=0)),
            missing_depth_sample=_first(option_chain.get("missing_depth_sample"), r.get("missing_depth_sample"), default=[]),
            entry_timing_status=str(_first(entry.get("entry_timing_status"), r.get("entry_timing_status"), default=_NOT_AVAILABLE)),
            available_timeframes=_first(entry.get("available_timeframes"), r.get("available_timeframes"), default=[]),
            missing_timeframes=_first(entry.get("missing_timeframes"), r.get("missing_timeframes"), default=[]),
            skipped_timeframes=_first(entry.get("skipped_timeframes"), r.get("skipped_timeframes"), default=[]),
            trade_permission_impact=str(_first(entry.get("trade_permission_impact"), r.get("trade_permission_impact"), default=_NOT_AVAILABLE)),
            expiry_universe_status=str(_first(expiry.get("expiry_universe_status"), r.get("expiry_universe_status"), default=_NOT_AVAILABLE)),
            selected_expiry=str(_first(expiry.get("selected_expiry"), r.get("selected_expiry"), r.get("expiry"), default=_NOT_AVAILABLE)),
            available_expiries=_first(expiry.get("available_expiries"), r.get("available_expiries"), default=[]),
            external_context_freshness_status=str(_first(context.get("freshness_status"), r.get("external_context_freshness_status"), r.get("context_freshness_status"), default=_NOT_AVAILABLE)),
            context_data_date=str(_first(context.get("context_data_date"), context.get("data_date"), r.get("context_data_date"), default=_NOT_AVAILABLE)),
            market_date=str(_first(context.get("market_date"), r.get("market_date"), default=_NOT_AVAILABLE)),
            is_intraday_live=_first(context.get("is_intraday_live"), r.get("is_intraday_live"), default=_NOT_AVAILABLE),
            analysis_mode=str(_first(basis.get("analysis_mode"), r.get("analysis_mode"), default=_NOT_AVAILABLE)),
            deep_matrix_status=str(_first(basis.get("deep_matrix_status"), r.get("deep_matrix_status"), default=_NOT_AVAILABLE)),
            ai_shadow_status=str(_first(basis.get("ai_shadow_status"), r.get("ai_shadow_status"), default=_NOT_AVAILABLE)),
            execution_decision_basis=str(_first(basis.get("execution_decision_basis"), r.get("execution_decision_basis"), default=_NOT_AVAILABLE)),
            selected_strategy_display=selected_display,
            risk_evaluation_status=risk_status,
            capital_available_display=capital_available_display,
            capital_truth_status=capital_truth_status,
            observability_status=str(_first(r.get("observability_status"), r.get("post_decision_event_status"), default=_NOT_AVAILABLE)),
            post_decision_event_status=str(_first(r.get("post_decision_event_status"), r.get("event_status"), default=_NOT_AVAILABLE)),
        ).to_dict()
        # Backward-compatible aliases: existing dashboard/report keys remain available.
        row.setdefault("decision_reason", row["decision_reason_code"])
        row.setdefault("selected_strategy", row["selected_strategy_display"])
        row.setdefault("instrument", row["symbol"])
        return row

    @classmethod
    def normalize_records(cls, records: Iterable[Mapping[str, Any]] | None) -> List[Dict[str, Any]]:
        return [cls.normalize_record(r) for r in list(records or []) if isinstance(r, Mapping)]

    @classmethod
    def payload(cls, records: Iterable[Mapping[str, Any]] | None) -> Dict[str, Any]:
        rows = cls.normalize_records(records)
        return {
            "status": "OK",
            "schema_version": "v11_28_142",
            "truth_rows": rows,
            "row_count": len(rows),
            "decision_truth_source": "PUBLISHED_DECISION_TRUTH_PAYLOADS",
            "scan_health_truth_source": "PUBLISHED_SCAN_HEALTH_TRUTH_PAYLOADS",
            "fake_health_values": False,
        }
