from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timezone
from typing import Any, Dict, Mapping, Optional, Tuple
from zoneinfo import ZoneInfo

SCHEMA_VERSION = "11.28.56"
DEFAULT_EXCHANGE_TIMEZONE = "Asia/Kolkata"
DEFAULT_MAX_CLOCK_DRIFT_MS = 2000
DEFAULT_MAX_EVENT_AGE_SECONDS = 10

_TIMESTAMP_KEYS: Tuple[str, ...] = (
    "exchange_timestamp",
    "tick_timestamp",
    "last_tick_at",
    "quote_timestamp",
    "broker_timestamp",
    "order_timestamp",
    "exchange_update_time",
    "candle_close_time",
    "event_time",
    "timestamp",
    "created_at",
    "logged_at",
)

@dataclass(frozen=True)
class UnifiedTimeSnapshot:
    schema_version: str
    time_authority: str
    timestamp_utc: str
    timestamp_local: str
    epoch_ms: int
    exchange_timezone: str
    business_date: str
    market_session_state: str
    clock_drift_ms: int
    event_age_ms: int
    drift_status: str
    freshness_status: str
    event_timestamp_source: str
    original_event_timestamp: str
    normalized_event_timestamp_utc: str
    normalized_event_timestamp_local: str
    action: str
    reason: str
    dynamic_data_only: bool = True
    fake_dummy_data: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

class UnifiedTimeAuthority:
    """Single time authority for decision, candles, quotes, orders, alerts and reports.

    This class does not call brokers and does not fabricate market data. It only
    normalizes timestamps into one exchange-aware contract and flags drift/staleness.
    Any module can still calculate domain results, but shared timestamps should be
    stamped through this authority before reaching dashboard/report/audit/decision gates.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings
        self.exchange_timezone = str(self._get("unified_truth.time.exchange_timezone", DEFAULT_EXCHANGE_TIMEZONE))
        self.max_clock_drift_ms = int(self._get("unified_truth.time.max_clock_drift_ms", DEFAULT_MAX_CLOCK_DRIFT_MS))
        self.max_event_age_seconds = int(self._get("unified_truth.time.max_event_age_seconds", DEFAULT_MAX_EVENT_AGE_SECONDS))
        self.authority_name = str(self._get("unified_truth.time.authority", "UNIFIED_TIME_AUTHORITY"))
        try:
            self.tz = ZoneInfo(self.exchange_timezone)
        except Exception:
            self.exchange_timezone = DEFAULT_EXCHANGE_TIMEZONE
            self.tz = ZoneInfo(DEFAULT_EXCHANGE_TIMEZONE)

    def now_utc(self) -> datetime:
        return datetime.now(timezone.utc)

    def now_local(self) -> datetime:
        return self.now_utc().astimezone(self.tz)

    def now_iso(self) -> str:
        return self.now_local().replace(microsecond=0).isoformat()

    def today(self) -> date:
        return self.now_local().date()

    def today_str(self) -> str:
        return self.today().isoformat()

    def business_date(self, now: Optional[datetime] = None) -> str:
        local = (now or self.now_utc()).astimezone(self.tz)
        return local.date().isoformat()

    def market_session_state(self, now: Optional[datetime] = None) -> str:
        local = (now or self.now_utc()).astimezone(self.tz)
        if local.weekday() >= 5:
            return "WEEKEND_CLOSED"
        t = local.time()
        if t < time(9, 0):
            return "PRE_MARKET"
        if time(9, 0) <= t < time(9, 15):
            return "PRE_OPEN"
        if time(9, 15) <= t <= time(15, 30):
            return "REGULAR_SESSION"
        if time(15, 30) < t <= time(16, 0):
            return "POST_CLOSE"
        return "MARKET_CLOSED"

    def normalize_datetime(self, value: Any) -> Optional[datetime]:
        if value in (None, "", "None", "null", "—"):
            return None
        if isinstance(value, datetime):
            dt = value
        elif isinstance(value, date):
            dt = datetime.combine(value, time(0, 0))
        elif isinstance(value, (int, float)):
            raw = float(value)
            # auto-detect seconds vs milliseconds
            if raw > 10_000_000_000:
                raw = raw / 1000.0
            try:
                dt = datetime.fromtimestamp(raw, tz=timezone.utc)
            except Exception:
                return None
        else:
            text = str(value).strip()
            if not text:
                return None
            text = text.replace("Z", "+00:00")
            try:
                dt = datetime.fromisoformat(text)
            except Exception:
                # common broker format fallback
                for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%Y/%m/%d %H:%M:%S"):
                    try:
                        dt = datetime.strptime(text, fmt)
                        break
                    except Exception:
                        dt = None  # type: ignore[assignment]
                if dt is None:
                    return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=self.tz)
        return dt.astimezone(timezone.utc)

    def extract_event_timestamp(self, record: Mapping[str, Any]) -> Tuple[str, Any, Optional[datetime]]:
        for key in _TIMESTAMP_KEYS:
            if key in record and record.get(key) not in (None, "", "None", "null", "—"):
                parsed = self.normalize_datetime(record.get(key))
                if parsed:
                    return key, record.get(key), parsed
        return "SYSTEM_NOW", "", None

    def snapshot(self, record: Optional[Mapping[str, Any]] = None, *, event_time: Any = None) -> UnifiedTimeSnapshot:
        now = self.now_utc()
        local = now.astimezone(self.tz)
        source = "EXPLICIT_EVENT_TIME" if event_time not in (None, "", "None", "null") else "SYSTEM_NOW"
        original: Any = event_time or ""
        event_dt: Optional[datetime] = self.normalize_datetime(event_time) if event_time not in (None, "", "None", "null") else None
        if event_dt is None and record:
            source, original, event_dt = self.extract_event_timestamp(record)
        if event_dt is None:
            event_dt = now
        event_local = event_dt.astimezone(self.tz)
        drift_ms = int(abs((now - event_dt).total_seconds()) * 1000)
        event_age_ms = int(max(0.0, (now - event_dt).total_seconds()) * 1000)
        drift_status = "IN_SYNC" if drift_ms <= self.max_clock_drift_ms else "CLOCK_DRIFT_WARNING"
        freshness_status = "FRESH" if event_age_ms <= self.max_event_age_seconds * 1000 else "STALE_EVENT_TIME"
        action = "ALLOW" if drift_status == "IN_SYNC" and freshness_status == "FRESH" else "WAIT"
        reason = "Timestamp normalized by Unified Time Authority."
        if drift_status != "IN_SYNC":
            reason = f"Clock drift {drift_ms}ms exceeds configured tolerance {self.max_clock_drift_ms}ms."
        if freshness_status != "FRESH":
            reason = f"Event age {event_age_ms}ms exceeds configured freshness {self.max_event_age_seconds * 1000}ms."
        return UnifiedTimeSnapshot(
            schema_version=SCHEMA_VERSION,
            time_authority=self.authority_name,
            timestamp_utc=now.replace(microsecond=0).isoformat(),
            timestamp_local=local.replace(microsecond=0).isoformat(),
            epoch_ms=int(now.timestamp() * 1000),
            exchange_timezone=self.exchange_timezone,
            business_date=local.date().isoformat(),
            market_session_state=self.market_session_state(now),
            clock_drift_ms=drift_ms,
            event_age_ms=event_age_ms,
            drift_status=drift_status,
            freshness_status=freshness_status,
            event_timestamp_source=source,
            original_event_timestamp=str(original or ""),
            normalized_event_timestamp_utc=event_dt.replace(microsecond=0).isoformat(),
            normalized_event_timestamp_local=event_local.replace(microsecond=0).isoformat(),
            action=action,
            reason=reason,
        )

    def stamp_record(self, category: str, record: Mapping[str, Any]) -> Dict[str, Any]:
        r = dict(record)
        snap = self.snapshot(r)
        r.setdefault("timestamp", snap.timestamp_local)
        r.setdefault("logged_at", snap.timestamp_local)
        r.setdefault("unified_time_schema_version", snap.schema_version)
        r.setdefault("time_authority", snap.time_authority)
        r.setdefault("unified_timestamp_utc", snap.timestamp_utc)
        r.setdefault("unified_timestamp_local", snap.timestamp_local)
        r.setdefault("unified_epoch_ms", snap.epoch_ms)
        r.setdefault("exchange_timezone", snap.exchange_timezone)
        r.setdefault("business_date", snap.business_date)
        r.setdefault("market_session_state", snap.market_session_state)
        r.setdefault("clock_drift_ms", snap.clock_drift_ms)
        r.setdefault("event_age_ms", snap.event_age_ms)
        r.setdefault("clock_drift_status", snap.drift_status)
        r.setdefault("freshness_status", snap.freshness_status)
        r.setdefault("event_timestamp_source", snap.event_timestamp_source)
        r.setdefault("normalized_event_timestamp_utc", snap.normalized_event_timestamp_utc)
        r.setdefault("normalized_event_timestamp_local", snap.normalized_event_timestamp_local)
        r.setdefault("time_truth_action", snap.action)
        r.setdefault("time_truth_reason", snap.reason)
        r.setdefault("time_truth_source_category", category)
        return r

    def to_truth_layer(self, base: Mapping[str, Any], record: Optional[Mapping[str, Any]] = None) -> Dict[str, Any]:
        snap = self.snapshot(record)
        status = "LIVE_FULL" if snap.action == "ALLOW" else "STALE"
        score = 100.0 if status == "LIVE_FULL" else 55.0
        row = {
            **dict(base),
            "layer": "TIME_CLOCK_TRUTH",
            "status": status,
            "approved": snap.action == "ALLOW",
            "score": score,
            "action": snap.action,
            "reason": snap.reason,
            "reasons": snap.reason,
            "centralized_truth": True,
            "no_private_module_data": True,
        }
        for key, value in snap.to_dict().items():
            row[f"diagnostics.{key}"] = value
        return row

    def _get(self, key: str, default: Any = None) -> Any:
        try:
            return self.settings.get(key, default)
        except Exception:
            return default
