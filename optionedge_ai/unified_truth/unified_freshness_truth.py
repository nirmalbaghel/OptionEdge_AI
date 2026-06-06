from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from typing import Any, Dict, Mapping, Optional, Tuple

from optionedge_ai.unified_truth.unified_time_truth import UnifiedTimeAuthority

FRESHNESS_LATENCY_VERSION = "11.28.59"
FRESHNESS_TRUTH_LAYER = "FRESHNESS_LATENCY_TRUTH"

# Component -> (timestamp field aliases, explicit age-ms aliases, default threshold ms, required category tokens)
COMPONENTS: Tuple[Tuple[str, Tuple[str, ...], Tuple[str, ...], int, Tuple[str, ...]], ...] = (
    ("quote", ("quote_timestamp", "tick_timestamp", "last_tick_at", "exchange_timestamp", "last_price_timestamp"), ("quote_age_ms", "tick_age_ms", "ltp_age_ms"), 2500, ("quote", "tick", "market", "option", "kite")),
    ("candle", ("candle_close_time", "latest_candle_time", "candle_timestamp", "bar_close_time"), ("candle_age_ms", "candle_age_sec"), 90000, ("candle", "chart", "mtf")),
    ("option_chain", ("option_chain_timestamp", "option_chain_snapshot_timestamp", "chain_timestamp", "option_quote_timestamp"), ("option_chain_age_ms", "option_chain_age_sec"), 3000, ("option", "chain", "greek", "iv", "oi")),
    ("broker_position", ("broker_position_timestamp", "position_timestamp", "broker_reconciliation_timestamp", "positions_at"), ("broker_position_age_ms", "broker_position_age_sec"), 5000, ("broker", "position", "reconciliation")),
    ("capital", ("capital_snapshot_timestamp", "wallet_timestamp", "risk_snapshot_timestamp", "capital_at"), ("capital_snapshot_age_ms", "capital_snapshot_age_sec"), 10000, ("capital", "risk", "wallet", "margin")),
    ("order_status", ("order_status_timestamp", "order_update_time", "exchange_update_time", "broker_order_timestamp", "order_timestamp"), ("order_status_age_ms", "order_status_age_sec"), 5000, ("order", "execution", "fill", "trade", "lifecycle")),
)


def _clean(value: Any) -> str:
    text = str(value or "").strip()
    return "" if text.upper() in {"NONE", "NULL", "NAN", "—"} else text


def _to_float(value: Any) -> Optional[float]:
    if value in (None, "", "None", "null", "—"):
        return None
    try:
        return float(value)
    except Exception:
        return None


@dataclass(frozen=True)
class FreshnessComponentResult:
    component: str
    status: str
    action: str
    score: float
    age_ms: int
    threshold_ms: int
    timestamp_source: str
    reason: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class FreshnessLatencyResult:
    timestamp: str
    truth_id: str
    correlation_id: str
    source_category: str
    instrument: str
    freshness_status: str
    freshness_action: str
    freshness_score: float
    freshness_reason: str
    freshness_components_checked: str
    freshness_components_fresh: str
    freshness_components_stale: str
    freshness_components_missing: str
    quote_age_ms: int = -1
    candle_age_sec: float = -1.0
    option_chain_age_sec: float = -1.0
    broker_position_age_sec: float = -1.0
    capital_snapshot_age_sec: float = -1.0
    order_status_age_sec: float = -1.0
    max_observed_age_ms: int = 0
    freshness_latency_contract_version: str = FRESHNESS_LATENCY_VERSION
    truth_layer: str = FRESHNESS_TRUTH_LAYER
    latency_contract: str = "Data availability is not enough: quote, candle, option-chain, broker-position, capital and order-status freshness must be centrally measured before execution."
    no_stale_execution_contract: str = "freshness failed = no execution; dashboard/report may show stale data only as warning."
    fake_dummy_data: bool = False
    dynamic_data_only: bool = True

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class UnifiedFreshnessLatencyAuthority:
    """Central freshness and latency truth for shared trading data.

    It does not fetch broker data and does not fabricate rows. It measures the
    age of timestamps/explicit age fields already present in domain records and
    publishes a single contract that decision, dashboard, Excel/report, alerts
    and audit can all trust. Missing required freshness evidence is visible and
    can be blocked by hard enforcement.
    """

    def __init__(self, settings: Any = None, time_authority: UnifiedTimeAuthority | None = None) -> None:
        self.settings = settings
        self.time_authority = time_authority or UnifiedTimeAuthority(settings)
        self.thresholds = {name: int(self._get(f"unified_truth.freshness.max_{name}_age_ms", default)) for name, _, _, default, _ in COMPONENTS}
        self.require_timestamp_for_unknown = bool(self._get("unified_truth.freshness.require_timestamp_for_unknown", False))

    def evaluate(self, category: str, record: Mapping[str, Any]) -> FreshnessLatencyResult:
        now = self.time_authority.now_utc()
        category_l = str(category or "").lower()
        checked: list[FreshnessComponentResult] = []
        for name, ts_keys, age_keys, default_threshold, tokens in COMPONENTS:
            required = any(t in category_l for t in tokens) or any(_clean(record.get(k)) for k in ts_keys + age_keys)
            if not required:
                continue
            checked.append(self._evaluate_component(name, ts_keys, age_keys, self.thresholds.get(name, default_threshold), record, now))

        if not checked and self.require_timestamp_for_unknown:
            checked.append(self._evaluate_generic(record, now))
        if not checked:
            status, action, score, reason = "FRESHNESS_NOT_APPLICABLE", "ALLOW", 100.0, "No reusable live-data freshness component was required for this record."
        else:
            stale = [c for c in checked if c.status == "STALE"]
            missing = [c for c in checked if c.status == "MISSING_FRESHNESS_EVIDENCE"]
            scores = [c.score for c in checked]
            if stale:
                status, action, score, reason = "FRESHNESS_STALE", "NO_TRADE", min(scores), "Stale data components: " + ",".join(c.component for c in stale)
            elif missing:
                status, action, score, reason = "FRESHNESS_MISSING", "WAIT", min(scores), "Missing freshness evidence for: " + ",".join(c.component for c in missing)
            else:
                status, action, score, reason = "FRESHNESS_OK", "ALLOW", min(scores), "All required freshness components are within tolerance."

        def age(component: str, divisor: float = 1.0, default: float = -1.0) -> float:
            for c in checked:
                if c.component == component:
                    return round(c.age_ms / divisor, 3)
            return default

        max_age = max((c.age_ms for c in checked if c.age_ms >= 0), default=0)
        fresh = [c.component for c in checked if c.status == "FRESH"]
        stale = [c.component for c in checked if c.status == "STALE"]
        missing = [c.component for c in checked if c.status == "MISSING_FRESHNESS_EVIDENCE"]
        return FreshnessLatencyResult(
            timestamp=str(record.get("timestamp") or record.get("logged_at") or self.time_authority.now_iso()),
            truth_id=str(record.get("truth_id") or "NO_TRUTH_ID"),
            correlation_id=str(record.get("correlation_id") or "NO_CORRELATION_ID"),
            source_category=str(category or record.get("source_category") or "UNKNOWN"),
            instrument=str(record.get("instrument") or record.get("symbol") or record.get("underlying") or "").upper(),
            freshness_status=status,
            freshness_action=action,
            freshness_score=round(float(score), 2),
            freshness_reason=reason,
            freshness_components_checked="|".join(c.component for c in checked) or "NONE_REQUIRED",
            freshness_components_fresh="|".join(fresh),
            freshness_components_stale="|".join(stale),
            freshness_components_missing="|".join(missing),
            quote_age_ms=int(age("quote", 1, -1)),
            candle_age_sec=float(age("candle", 1000.0, -1.0)),
            option_chain_age_sec=float(age("option_chain", 1000.0, -1.0)),
            broker_position_age_sec=float(age("broker_position", 1000.0, -1.0)),
            capital_snapshot_age_sec=float(age("capital", 1000.0, -1.0)),
            order_status_age_sec=float(age("order_status", 1000.0, -1.0)),
            max_observed_age_ms=int(max_age),
        )

    def stamp_record(self, category: str, record: Dict[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        result = self.evaluate(category, r)
        r.setdefault("freshness_latency_contract_version", FRESHNESS_LATENCY_VERSION)
        r.setdefault("freshness_truth_layer", FRESHNESS_TRUTH_LAYER)
        r["latency_status"] = result.freshness_status
        r["latency_action"] = result.freshness_action
        r["latency_score"] = result.freshness_score
        r["latency_reason"] = result.freshness_reason
        r["freshness_components_checked"] = result.freshness_components_checked
        r["freshness_components_stale"] = result.freshness_components_stale
        r["freshness_components_missing"] = result.freshness_components_missing
        r["quote_age_ms"] = result.quote_age_ms
        r["candle_age_sec"] = result.candle_age_sec
        r["option_chain_age_sec"] = result.option_chain_age_sec
        r["broker_position_age_sec"] = result.broker_position_age_sec
        r["capital_snapshot_age_sec"] = result.capital_snapshot_age_sec
        r["order_status_age_sec"] = result.order_status_age_sec
        r["max_observed_age_ms"] = result.max_observed_age_ms
        r["no_stale_execution_contract"] = result.no_stale_execution_contract
        return r

    def mirror_categories(self, category: str, record: Mapping[str, Any]) -> list[tuple[str, Dict[str, Any]]]:
        if str(category or "").startswith("unified_freshness_"):
            return []
        result = self.evaluate(category, record)
        row = result.to_dict()
        row.update({
            "status": result.freshness_status,
            "action": result.freshness_action,
            "score": result.freshness_score,
            "reason": result.freshness_reason,
            "truth_id": record.get("truth_id") or result.truth_id,
            "correlation_id": record.get("correlation_id") or result.correlation_id,
            "decision_id": record.get("decision_id", ""),
            "trade_id": record.get("trade_id", ""),
            "snapshot_id": record.get("snapshot_id", ""),
            "instrument": record.get("instrument") or record.get("symbol") or result.instrument,
        })
        rows = [("unified_freshness_latency_truth", row), ("unified_freshness_latency_status", row)]
        if result.freshness_status in {"FRESHNESS_STALE", "FRESHNESS_MISSING"}:
            rows.append(("unified_freshness_latency_violations", {**row, "status": "FRESHNESS_LATENCY_VIOLATION", "action": result.freshness_action, "reason": result.freshness_reason}))
        return rows

    def build_layer(self, base: Mapping[str, Any], decision: Any) -> Dict[str, Any]:
        metadata = getattr(decision, "metadata", {}) or {}
        if not isinstance(metadata, Mapping):
            metadata = {}
        payload = {**dict(base), **dict(metadata)}
        for attr in ("quote_timestamp", "latest_candle_time", "option_chain_timestamp", "broker_position_timestamp", "capital_snapshot_timestamp", "order_status_timestamp"):
            value = getattr(decision, attr, None)
            if value not in (None, ""):
                payload[attr] = value
        result = self.evaluate("unified_decision_truth", payload)
        status = "LIVE_FULL" if result.freshness_status in {"FRESHNESS_OK", "FRESHNESS_NOT_APPLICABLE"} else ("STALE" if result.freshness_status == "FRESHNESS_STALE" else "LIVE_PARTIAL")
        action = "ALLOW" if status == "LIVE_FULL" else ("NO_TRADE" if result.freshness_status == "FRESHNESS_STALE" else "WAIT")
        return {
            **dict(base),
            "layer": FRESHNESS_TRUTH_LAYER,
            "truth_layer": FRESHNESS_TRUTH_LAYER,
            "status": status,
            "approved": action == "ALLOW",
            "score": result.freshness_score,
            "action": action,
            "reason": result.freshness_reason,
            "reasons": result.freshness_reason,
            "centralized_truth": True,
            "no_private_module_data": True,
            "diagnostics.freshness_status": result.freshness_status,
            "diagnostics.quote_age_ms": result.quote_age_ms,
            "diagnostics.candle_age_sec": result.candle_age_sec,
            "diagnostics.option_chain_age_sec": result.option_chain_age_sec,
            "diagnostics.broker_position_age_sec": result.broker_position_age_sec,
            "diagnostics.capital_snapshot_age_sec": result.capital_snapshot_age_sec,
            "diagnostics.order_status_age_sec": result.order_status_age_sec,
            "diagnostics.max_observed_age_ms": result.max_observed_age_ms,
            "diagnostics.freshness_components_checked": result.freshness_components_checked,
            "diagnostics.freshness_components_stale": result.freshness_components_stale,
            "diagnostics.freshness_components_missing": result.freshness_components_missing,
            "diagnostics.contract": result.latency_contract,
        }

    def _evaluate_component(self, name: str, ts_keys: Tuple[str, ...], age_keys: Tuple[str, ...], threshold_ms: int, record: Mapping[str, Any], now: datetime) -> FreshnessComponentResult:
        for key in age_keys:
            value = _to_float(record.get(key))
            if value is not None:
                age_ms = int(value * 1000) if key.endswith("_sec") else int(value)
                return self._component_result(name, age_ms, threshold_ms, key)
        for key in ts_keys:
            text = _clean(record.get(key))
            if text:
                dt = self.time_authority.normalize_datetime(record.get(key))
                if dt:
                    age_ms = int(max(0.0, (now - dt).total_seconds()) * 1000)
                    return self._component_result(name, age_ms, threshold_ms, key)
        return FreshnessComponentResult(name, "MISSING_FRESHNESS_EVIDENCE", "WAIT", 45.0, -1, threshold_ms, "MISSING", f"Missing timestamp/age for {name} freshness.")

    def _evaluate_generic(self, record: Mapping[str, Any], now: datetime) -> FreshnessComponentResult:
        source, original, dt = self.time_authority.extract_event_timestamp(record)
        if not dt:
            return FreshnessComponentResult("event", "MISSING_FRESHNESS_EVIDENCE", "WAIT", 45.0, -1, 10000, "MISSING", "No event timestamp available.")
        age_ms = int(max(0.0, (now - dt).total_seconds()) * 1000)
        return self._component_result("event", age_ms, 10000, source)

    def _component_result(self, name: str, age_ms: int, threshold_ms: int, source: str) -> FreshnessComponentResult:
        if age_ms <= threshold_ms:
            return FreshnessComponentResult(name, "FRESH", "ALLOW", 100.0, age_ms, threshold_ms, source, f"{name} age {age_ms}ms <= {threshold_ms}ms")
        ratio = min(1.0, threshold_ms / max(float(age_ms), 1.0))
        score = max(0.0, round(100.0 * ratio, 2))
        return FreshnessComponentResult(name, "STALE", "NO_TRADE", score, age_ms, threshold_ms, source, f"{name} age {age_ms}ms exceeds {threshold_ms}ms")

    def _get(self, key: str, default: Any) -> Any:
        try:
            if self.settings is not None and hasattr(self.settings, "get"):
                return self.settings.get(key, default)
        except Exception:
            pass
        return default
