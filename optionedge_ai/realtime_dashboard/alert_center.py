"""Alert Center / Siren / Notification Intelligence data contract.

Phase 20 dashboard-only alert intelligence. This module consumes already-
published alert, audit, runtime, execution and risk rows supplied by the
RealtimeDashboardDataService. It never calls broker/Kite/Telegram APIs, never
sends Telegram messages, never fetches historical data, never places orders,
and never recomputes live decisions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

SIREN_EVENT_TYPES = {
    "ORDER_EXECUTED", "TRADE_ENTERED", "TRADE_EXITED", "SL_HIT", "TARGET_HIT",
    "LIVE_ORDER_REJECTED", "BROKER_DESYNC_FATAL", "KILL_SWITCH_TRIGGERED",
    "PROTECTION_MISSING", "POSITION_MISMATCH",
}

SIREN_SILENT_EVENT_TYPES = {
    "NO_TRADE", "TRADE_WATCH", "TRADE_SETUP_FORMING", "WAIT_FOR_MTF_ALIGNMENT",
    "WAIT_FOR_EV_POSITIVE", "WAIT_FOR_POP_REPAIR", "WAIT_FOR_PRICE_IMPROVEMENT",
}

MEANINGFUL_TELEGRAM_EVENTS = {
    "ORDER_EXECUTED", "TRADE_ENTERED", "TRADE_EXITED", "SL_HIT", "TARGET_HIT",
    "LIVE_ORDER_REJECTED", "BROKER_DESYNC_FATAL", "KILL_SWITCH_TRIGGERED",
    "PROTECTION_MISSING", "POSITION_MISMATCH", "HIGH_QUALITY_OPPORTUNITY",
    "MARKET_TRADE_WORTHY", "CHART_PATTERN_FORMING", "CANDLE_PATTERN_FORMING",
    "MAJOR_DATA_QUALITY_ISSUE", "RISK_BREACH", "SYSTEM_PAUSED", "CRITICAL_RUNTIME_ISSUE",
}

STARTUP_DIAGNOSTIC_MARKERS = {
    "STARTUP", "STARTUP_ROUTE_VERIFICATION", "ROUTE_VERIFICATION", "DIAGNOSTIC_PING",
    "HEARTBEAT", "TELEGRAM ROUTE IS ACTIVE", "ROUTINE DIAGNOSTIC", "LOW_VALUE_DIAGNOSTIC",
}

CHART_ATTACHMENT_EVENTS = {
    "TRADE_SETUP_FORMING", "HIGH_QUALITY_OPPORTUNITY", "CHART_PATTERN_FORMING",
    "CANDLE_PATTERN_FORMING", "TRADE_ENTERED", "TRADE_EXITED", "ENTRY", "EXIT",
}

SAFETY_CONTRACT = {
    "read_published_rows_only": True,
    "broker_kite_call": False,
    "telegram_api_call": False,
    "telegram_send_from_dashboard": False,
    "order_api_call": False,
    "historical_fetch_from_dashboard": False,
    "decision_recompute_from_dashboard": False,
    "browser_audio_autoplay_from_server": False,
    "fake_dummy_values": False,
}

SIREN_METADATA = {
    "sound_profile": "CRITICAL_PULSE_ALARM_MP3",
    "default_sound_name": "Critical Pulse Alarm MP3",
    "siren_enabled": True,
    "volume_default": 0.85,
    "mute_supported": True,
    "snooze_supported": True,
    "repeat_until_ack_supported": True,
    "browser_activation_required": True,
    "inactive_tab_expected_behavior": "Siren metadata is emitted for browser-side handling; actual playback depends on browser activation policy.",
    "test_siren_supported": True,
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", [], {}):
            return value
    return default


def _boolish(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().upper() in {"1", "TRUE", "YES", "Y", "ACK", "ACKNOWLEDGED", "MUTED", "SNOOZED"}


def _normalize_event_type(row: dict[str, Any]) -> str:
    text = str(_first(row.get("event_type"), row.get("type"), row.get("category"), row.get("alert_type"), row.get("event"), default="")).upper().strip()
    if text:
        return text.replace(" ", "_").replace("-", "_")
    blob = " ".join(str(row.get(k, "")) for k in ("message", "reason", "source", "category")).upper()
    for event in SIREN_EVENT_TYPES | SIREN_SILENT_EVENT_TYPES | MEANINGFUL_TELEGRAM_EVENTS:
        if event in blob:
            return event
    if "KILL" in blob and "SWITCH" in blob:
        return "KILL_SWITCH_TRIGGERED"
    if "PROTECTION" in blob and "MISSING" in blob:
        return "PROTECTION_MISSING"
    if "POSITION" in blob and "MISMATCH" in blob:
        return "POSITION_MISMATCH"
    return "UNKNOWN"


def _normalize_symbol(record: dict[str, Any]) -> str:
    direct = _first(record.get("selected_symbol"), record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if direct:
        text = str(direct).upper()
        if "BANKNIFTY" in text:
            return "BANKNIFTY"
        if "NIFTY" in text:
            return "NIFTY"
        return text
    blob = " ".join(str(record.get(k, "")) for k in ("message", "trade_id", "decision_id", "alert_id"))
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
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("event_time"), default=""))


def _severity(row: dict[str, Any]) -> str:
    value = str(_first(row.get("severity"), row.get("level"), row.get("priority"), default="INFO")).upper()
    if value in {"FATAL", "CRITICAL", "ERROR", "WARNING", "WARN", "INFO", "DEBUG"}:
        return "WARNING" if value == "WARN" else value
    event_type = _normalize_event_type(row)
    if event_type in {"BROKER_DESYNC_FATAL", "KILL_SWITCH_TRIGGERED", "POSITION_MISMATCH", "LIVE_ORDER_REJECTED"}:
        return "CRITICAL"
    if event_type in {"PROTECTION_MISSING", "SL_HIT", "TARGET_HIT"}:
        return "WARNING"
    return "INFO"


def _message(row: dict[str, Any]) -> str:
    return str(_first(row.get("message"), row.get("reason"), row.get("description"), row.get("details"), default="Published alert row."))


def _is_startup_or_routine(row: dict[str, Any]) -> bool:
    blob = " ".join(str(row.get(k, "")) for k in ("event_type", "category", "source", "purpose", "message", "reason")).upper()
    return any(marker in blob for marker in STARTUP_DIAGNOSTIC_MARKERS)


class NotificationPolicyClassifier:
    """Classify notification routing from already-published alert evidence only."""

    sound_profile = "CRITICAL_PULSE_ALARM_MP3"
    default_sound_name = "Critical Pulse Alarm MP3"

    def classify(self, row: dict[str, Any]) -> dict[str, Any]:
        event_type = _normalize_event_type(row)
        severity = _severity(row)
        routine = _is_startup_or_routine(row)
        message = _message(row)
        blob = f"{event_type} {severity} {message} {row}".upper()

        siren_eligible = (event_type in SIREN_EVENT_TYPES) and not routine
        if event_type in SIREN_SILENT_EVENT_TYPES or routine:
            siren_eligible = False
        popup_eligible = severity in {"CRITICAL", "ERROR", "WARNING", "FATAL"} or event_type in SIREN_EVENT_TYPES
        telegram_eligible = (event_type in MEANINGFUL_TELEGRAM_EVENTS or severity in {"CRITICAL", "FATAL"}) and not routine
        if any(marker in blob for marker in STARTUP_DIAGNOSTIC_MARKERS):
            telegram_eligible = False
        chart_attachment_eligible = any(event in blob for event in CHART_ATTACHMENT_EVENTS) and not routine
        suppressed = routine or event_type in {"HEARTBEAT", "DEBUG", "NO_TRADE"} or (severity == "DEBUG")

        if siren_eligible:
            siren_reason = f"{event_type} is execution/risk critical and requires attention."
        elif routine:
            siren_reason = "Routine startup/diagnostic alert; siren suppressed."
        elif event_type in SIREN_SILENT_EVENT_TYPES:
            siren_reason = f"{event_type} is watch/wait informational; siren suppressed."
        else:
            siren_reason = "Alert does not meet critical siren policy."

        if telegram_eligible:
            telegram_reason = "Meaningful trade/risk/runtime event eligible for external notification policy."
        elif routine:
            telegram_reason = "Startup/routine diagnostic suppressed from Telegram policy."
        else:
            telegram_reason = "Not meaningful enough for Telegram policy."

        return {
            "event_type": event_type,
            "severity": severity,
            "siren_eligible": bool(siren_eligible),
            "siren_reason": siren_reason,
            "popup_eligible": bool(popup_eligible and not suppressed),
            "telegram_eligible": bool(telegram_eligible),
            "telegram_reason": telegram_reason,
            "chart_attachment_eligible": bool(chart_attachment_eligible),
            "sound_profile": self.sound_profile,
            "repeat_until_ack": bool(siren_eligible),
            "suppressed_low_value": bool(suppressed),
            "suppression_reason": "ROUTINE_OR_LOW_VALUE_DIAGNOSTIC" if suppressed else "",
            "next_action": "Acknowledge and investigate immediately." if siren_eligible else ("No action; suppressed diagnostic." if suppressed else "Review if relevant."),
        }


@dataclass(frozen=True)
class AlertCenterRow:
    alert_id: str = ""
    timestamp: str = ""
    symbol: str = ""
    mode: str = ""
    severity: str = "INFO"
    category: str = ""
    event_type: str = "UNKNOWN"
    message: str = ""
    source: str = ""
    siren_eligible: bool = False
    siren_reason: str = ""
    popup_eligible: bool = False
    telegram_eligible: bool = False
    telegram_reason: str = ""
    chart_attachment_eligible: bool = False
    sound_profile: str = "CRITICAL_PULSE_ALARM_MP3"
    repeat_until_ack: bool = False
    muted: bool = False
    snoozed_until: str = ""
    acknowledged: bool = False
    suppression_reason: str = ""
    next_action: str = "Review if relevant."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class AlertCenterDataContract:
    selected_symbol: str = "ALL"
    mode: str = ""
    start: str = ""
    end: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    critical_alert_rows: list[dict[str, Any]] = field(default_factory=list)
    trade_alert_rows: list[dict[str, Any]] = field(default_factory=list)
    execution_alert_rows: list[dict[str, Any]] = field(default_factory=list)
    risk_alert_rows: list[dict[str, Any]] = field(default_factory=list)
    data_quality_alert_rows: list[dict[str, Any]] = field(default_factory=list)
    runtime_alert_rows: list[dict[str, Any]] = field(default_factory=list)
    telegram_eligible_rows: list[dict[str, Any]] = field(default_factory=list)
    siren_eligible_rows: list[dict[str, Any]] = field(default_factory=list)
    muted_rows: list[dict[str, Any]] = field(default_factory=list)
    snoozed_rows: list[dict[str, Any]] = field(default_factory=list)
    acknowledged_rows: list[dict[str, Any]] = field(default_factory=list)
    suppressed_low_value_rows: list[dict[str, Any]] = field(default_factory=list)
    notification_policy_rows: list[dict[str, Any]] = field(default_factory=list)
    siren_metadata: dict[str, Any] = field(default_factory=lambda: dict(SIREN_METADATA))
    data_truth_status: str = "DATA_MISSING"
    empty_state: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=lambda: dict(SAFETY_CONTRACT))
    last_refresh_timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AlertCenterBuilder:
    """Build alert center data from already-published rows only."""

    def __init__(self, classifier: NotificationPolicyClassifier | None = None) -> None:
        self.classifier = classifier or NotificationPolicyClassifier()

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        mode: str | None = None,
        start: str | None = None,
        end: str | None = None,
        alert_rows: Iterable[dict[str, Any]] | None = None,
        audit_rows: Iterable[dict[str, Any]] | None = None,
        runtime_rows: Iterable[dict[str, Any]] | None = None,
        execution_rows: Iterable[dict[str, Any]] | None = None,
        risk_rows: Iterable[dict[str, Any]] | None = None,
        data_quality_rows: Iterable[dict[str, Any]] | None = None,
    ) -> AlertCenterDataContract:
        symbol = str(selected_symbol or "ALL").upper()
        rows = []
        for source_name, source_rows in (
            ("alerts", alert_rows), ("audit", audit_rows), ("runtime", runtime_rows),
            ("execution", execution_rows), ("risk", risk_rows), ("data_quality", data_quality_rows),
        ):
            for row in _for_symbol(source_rows, symbol):
                copy = dict(row)
                copy.setdefault("source", _first(copy.get("source"), default=source_name))
                rows.append(copy)

        alert_dicts: list[dict[str, Any]] = []
        for i, row in enumerate(sorted(rows, key=_time_key, reverse=True)):
            policy = self.classifier.classify(row)
            item = AlertCenterRow(
                alert_id=str(_first(row.get("alert_id"), row.get("event_id"), row.get("id"), default=f"ALERT-{i+1:05d}")),
                timestamp=str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("event_time"), default="")),
                symbol=_normalize_symbol(row) or symbol,
                mode=str(_first(row.get("mode"), row.get("execution_mode"), default=mode or "")),
                severity=policy["severity"],
                category=str(_first(row.get("category"), row.get("alert_category"), default="GENERAL")),
                event_type=policy["event_type"],
                message=_message(row),
                source=str(_first(row.get("source"), default="published_rows")),
                siren_eligible=policy["siren_eligible"],
                siren_reason=policy["siren_reason"],
                popup_eligible=policy["popup_eligible"],
                telegram_eligible=policy["telegram_eligible"],
                telegram_reason=policy["telegram_reason"],
                chart_attachment_eligible=policy["chart_attachment_eligible"],
                sound_profile=policy["sound_profile"],
                repeat_until_ack=policy["repeat_until_ack"],
                muted=_boolish(row.get("muted")),
                snoozed_until=str(_first(row.get("snoozed_until"), row.get("snooze_until"), default="")),
                acknowledged=_boolish(_first(row.get("acknowledged"), row.get("ack"), default=False)),
                suppression_reason=policy["suppression_reason"],
                next_action=policy["next_action"],
            ).to_dict()
            alert_dicts.append(item)

        critical = [r for r in alert_dicts if r["severity"] in {"CRITICAL", "FATAL", "ERROR"} or r["siren_eligible"]]
        trade = [r for r in alert_dicts if r["event_type"] in {"TRADE_ENTERED", "TRADE_EXITED", "ORDER_EXECUTED", "HIGH_QUALITY_OPPORTUNITY", "MARKET_TRADE_WORTHY"}]
        execution = [r for r in alert_dicts if r["event_type"] in {"ORDER_EXECUTED", "LIVE_ORDER_REJECTED", "PROTECTION_MISSING", "POSITION_MISMATCH", "FILL_UNVERIFIED"} or "EXECUTION" in r["category"].upper()]
        risk = [r for r in alert_dicts if r["event_type"] in {"SL_HIT", "TARGET_HIT", "KILL_SWITCH_TRIGGERED", "RISK_BREACH"} or "RISK" in r["category"].upper()]
        data_quality = [r for r in alert_dicts if "DATA" in r["event_type"] or "DATA" in r["category"].upper() or "STALE" in r["message"].upper()]
        runtime = [r for r in alert_dicts if "RUNTIME" in r["event_type"] or "SYSTEM" in r["category"].upper() or "STARTUP" in r["message"].upper()]
        siren = [r for r in alert_dicts if r["siren_eligible"]]
        telegram = [r for r in alert_dicts if r["telegram_eligible"]]
        suppressed = [r for r in alert_dicts if r["suppression_reason"]]
        muted = [r for r in alert_dicts if r["muted"]]
        snoozed = [r for r in alert_dicts if r["snoozed_until"]]
        acknowledged = [r for r in alert_dicts if r["acknowledged"]]
        empty = not alert_dicts
        return AlertCenterDataContract(
            selected_symbol=symbol,
            mode=mode or "",
            start=start or "",
            end=end or start or "",
            summary={
                "total_alerts": len(alert_dicts),
                "critical_count": len(critical),
                "siren_eligible_count": len(siren),
                "telegram_eligible_count": len(telegram),
                "suppressed_low_value_count": len(suppressed),
                "muted_count": len(muted),
                "snoozed_count": len(snoozed),
                "acknowledged_count": len(acknowledged),
                "sound_profile": SIREN_METADATA["default_sound_name"],
            },
            critical_alert_rows=critical[:500],
            trade_alert_rows=trade[:500],
            execution_alert_rows=execution[:500],
            risk_alert_rows=risk[:500],
            data_quality_alert_rows=data_quality[:500],
            runtime_alert_rows=runtime[:500],
            telegram_eligible_rows=telegram[:500],
            siren_eligible_rows=siren[:500],
            muted_rows=muted[:500],
            snoozed_rows=snoozed[:500],
            acknowledged_rows=acknowledged[:500],
            suppressed_low_value_rows=suppressed[:500],
            notification_policy_rows=alert_dicts[:1000],
            siren_metadata=dict(SIREN_METADATA),
            data_truth_status="DATA_MISSING" if empty else "PUBLISHED_ALERT_ROWS",
            empty_state={
                "is_empty": empty,
                "message": "No published alert/audit/runtime rows found." if empty else "Alert policy rows available from published evidence.",
                "fake_rows": False,
                "next_action": "Run paper/live session to publish alert rows." if empty else "Review critical/siren/Telegram eligibility before market action.",
            },
            drilldown_links=[
                {"label": "Unified Daily Trading Cockpit", "page_id": "commandcockpit", "description": "Action-first summary."},
                {"label": "Execution Truth", "page_id": "executiontruth", "description": "Execution risk events."},
                {"label": "Trade Review Journal", "page_id": "tradereviewjournal", "description": "Post-trade alert context."},
                {"label": "Runtime Control Panel", "page_id": "runtimecontrol", "description": "Runtime and shutdown state."},
            ],
            safety_contract=dict(SAFETY_CONTRACT),
            last_refresh_timestamp=_now_iso(),
        )


def build_alert_center(**kwargs: Any) -> AlertCenterDataContract:
    return AlertCenterBuilder().build(**kwargs)
