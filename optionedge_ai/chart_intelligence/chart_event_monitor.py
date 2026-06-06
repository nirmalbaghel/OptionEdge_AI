from __future__ import annotations

from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional
from uuid import uuid4

from optionedge_ai.runtime.market_hours_guard import MarketHoursGuard


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


@dataclass(frozen=True)
class ChartIntelligenceEvent:
    """Human/dashboard/DB friendly chart-intelligence event.

    This is intentionally compact. Full raw chart metadata remains in
    chart_intelligence and decision_raw logs. Events are what operators need
    to see quickly on dashboard popups / Telegram.
    """

    event_id: str
    timestamp: str
    schema_version: str
    decision_id: str
    trade_id: str
    snapshot_id: str
    instrument: str
    event_type: str
    severity: str
    alert: bool
    dashboard_popup: bool
    telegram_notify: bool
    final_direction: str
    previous_direction: str
    chart_score: float
    previous_chart_score: float
    score_change: float
    confidence: float
    mtf_alignment_score: float
    approved: bool
    primary_pattern: str
    primary_pattern_group: str
    primary_pattern_timeframe: str
    primary_pattern_direction: str
    primary_pattern_confidence: float
    invalidation_level: Any
    target_level: Any
    smc_mode: str
    smc_bias: str
    smc_score_adjustment: float
    smc_hard_reject_flag: bool
    smc_major_conflict_direction: str
    smc_conflict_score: float
    reason: str
    message: str
    metadata_json: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ChartIntelligenceEventMonitor:
    """Detects significant changes in chart intelligence and emits events.

    Design goals:
    - log every chart snapshot in compact form if configured;
    - alert only significant changes by default to avoid Telegram/dashboard spam;
    - use the same decision path for PAPER and LIVE. This monitor never changes
      the decision directly; it only logs/alerts operator-visible changes.
    """

    def __init__(self, settings: Any) -> None:
        cfg = settings.get("chart_intelligence.alerts", {}) or {}
        self.enabled = bool(cfg.get("enabled", True))
        self.log_all_updates = bool(cfg.get("log_all_updates", True))
        self.alert_on_initial_snapshot = bool(cfg.get("alert_on_initial_snapshot", False))
        self.alert_on_direction_change = bool(cfg.get("alert_on_direction_change", True))
        self.alert_on_smc_major_conflict = bool(cfg.get("alert_on_smc_major_conflict", True))
        self.alert_on_high_confidence_pattern = bool(cfg.get("alert_on_high_confidence_pattern", True))
        self.alert_on_chart_approval_change = bool(cfg.get("alert_on_chart_approval_change", True))
        self.score_change_threshold = _safe_float(cfg.get("score_change_threshold", 12.0), 12.0)
        self.high_confidence_pattern_threshold = _safe_float(cfg.get("high_confidence_pattern_threshold", 78.0), 78.0)
        self.dashboard_popup_enabled = bool(cfg.get("dashboard_popup_enabled", True))
        self.telegram_notify_enabled = bool(cfg.get("telegram_notify_enabled", True))
        self.min_popup_severity = str(cfg.get("min_popup_severity", "INFO")).upper()
        self.min_telegram_severity = str(cfg.get("min_telegram_severity", "WARNING")).upper()
        self.alert_only_market_hours = bool(cfg.get("alert_only_market_hours", True))
        self.suppress_after_market_close = bool(cfg.get("suppress_after_market_close", True))
        self.suppress_before_market_open = bool(cfg.get("suppress_before_market_open", True))
        self.market_guard = MarketHoursGuard(settings)
        self._last_by_instrument: Dict[str, Dict[str, Any]] = {}
        self._last_pattern_alert: Dict[str, str] = {}

    def evaluate(self, decision: Any) -> List[Dict[str, Any]]:
        if not self.enabled:
            return []
        chart = getattr(decision, "chart_snapshot", None)
        if chart is None:
            return []
        instrument = str(getattr(decision, "instrument", "UNKNOWN"))
        current = self._compact_chart(decision, chart)
        previous = self._last_by_instrument.get(instrument)
        events: List[ChartIntelligenceEvent] = []

        reasons: List[str] = []
        severity = "INFO"
        event_type = "CHART_SNAPSHOT_UPDATE"
        alert = False

        if previous is None:
            reasons.append("First chart-intelligence snapshot for this instrument in current runtime session")
            alert = self.alert_on_initial_snapshot
        else:
            if self.alert_on_direction_change and current["final_direction"] != previous.get("final_direction"):
                event_type = "CHART_DIRECTION_CHANGED"
                severity = "WARNING"
                alert = True
                reasons.append(f"Chart direction changed {previous.get('final_direction')} → {current['final_direction']}")
            if abs(current["chart_score"] - _safe_float(previous.get("chart_score"))) >= self.score_change_threshold:
                event_type = "CHART_SCORE_SHIFT" if not alert else event_type
                severity = "WARNING" if severity == "INFO" else severity
                alert = True
                reasons.append(f"Chart score changed by {current['chart_score'] - _safe_float(previous.get('chart_score')):+.2f}")
            if self.alert_on_chart_approval_change and bool(current["approved"]) != bool(previous.get("approved")):
                event_type = "CHART_APPROVAL_CHANGED" if not alert else event_type
                severity = "WARNING" if severity == "INFO" else severity
                alert = True
                reasons.append(f"Chart approval changed {previous.get('approved')} → {current['approved']}")

        if self.alert_on_smc_major_conflict and current["smc_hard_reject_flag"]:
            event_type = "SMC_MAJOR_CONFLICT"
            severity = "ERROR"
            alert = True
            reasons.append("Smart-money major conflict flag active")

        pattern_key = f"{instrument}:{current['primary_pattern']}:{current['primary_pattern_timeframe']}:{current['primary_pattern_direction']}"
        if (
            self.alert_on_high_confidence_pattern
            and current["primary_pattern_confidence"] >= self.high_confidence_pattern_threshold
            and self._last_pattern_alert.get(instrument) != pattern_key
        ):
            event_type = "HIGH_CONFIDENCE_CHART_PATTERN" if not alert else event_type
            severity = "WARNING" if severity == "INFO" else severity
            alert = True
            self._last_pattern_alert[instrument] = pattern_key
            reasons.append(f"High-confidence pattern detected: {current['primary_pattern']} ({current['primary_pattern_confidence']:.1f})")

        if not reasons:
            reasons.append("Chart intelligence snapshot updated")

        session = self.market_guard.status()
        alert_suppressed_by_market_hours = False
        if alert and self.alert_only_market_hours and not session.is_market_hours:
            if (session.is_after_close and self.suppress_after_market_close) or (session.is_before_open and self.suppress_before_market_open):
                alert = False
                alert_suppressed_by_market_hours = True
                severity = "INFO" if severity in {"INFO", "WARNING", "WARN"} else severity
                reasons.append(f"Alert suppressed by market-hours guard: {session.reason}")

        self._last_by_instrument[instrument] = current
        if self.log_all_updates or alert or alert_suppressed_by_market_hours:
            event = self._event(decision, current, previous, event_type, severity, alert, reasons)
            # Preserve explicit audit fields for dashboard/CSV visibility.
            row = event.to_dict()
            row["market_session_reason"] = session.reason
            row["market_hours"] = session.is_market_hours
            row["alert_suppressed_by_market_hours"] = alert_suppressed_by_market_hours
            events.append(row)
        return [e.to_dict() if hasattr(e, "to_dict") else e for e in events]

    def _compact_chart(self, decision: Any, chart: Any) -> Dict[str, Any]:
        metadata = getattr(chart, "metadata", {}) or {}
        smc = metadata.get("smart_money_chart", {}) or {}
        top = None
        signals = getattr(chart, "signals", []) or []
        if signals:
            top = sorted(signals, key=lambda s: _safe_float(getattr(s, "confidence", 0)), reverse=True)[0]
        return {
            "final_direction": str(getattr(chart, "final_direction", "UNKNOWN")),
            "chart_score": round(_safe_float(getattr(chart, "chart_score", 0)), 2),
            "confidence": round(_safe_float(getattr(chart, "confidence", 0)), 2),
            "mtf_alignment_score": round(_safe_float(getattr(chart, "mtf_alignment_score", 0)), 2),
            "approved": bool(getattr(chart, "approved", False)),
            "primary_pattern": str(getattr(top, "pattern_name", "NONE") if top else "NONE"),
            "primary_pattern_group": str(getattr(top, "pattern_group", "NONE") if top else "NONE"),
            "primary_pattern_timeframe": str(getattr(top, "timeframe", "NONE") if top else "NONE"),
            "primary_pattern_direction": str(getattr(top, "direction", "NONE") if top else "NONE"),
            "primary_pattern_confidence": round(_safe_float(getattr(top, "confidence", 0) if top else 0), 2),
            "invalidation_level": getattr(chart, "invalidation_level", None),
            "target_level": getattr(chart, "target_level", None),
            "smc_mode": str(smc.get("mode", "BALANCED")),
            "smc_bias": str(smc.get("bias", smc.get("dominant_bias", "NEUTRAL"))),
            "smc_score_adjustment": round(_safe_float(smc.get("adjustment", metadata.get("smc_score_adjustment", 0))), 2),
            "smc_hard_reject_flag": bool(smc.get("hard_reject_flag", False)),
            "smc_major_conflict_direction": str(smc.get("major_conflict_direction", "NONE")),
            "smc_conflict_score": round(_safe_float(smc.get("conflict_score", 0)), 2),
            "metadata_preview": {
                "signals_by_timeframe": metadata.get("signals_by_timeframe", {}),
                "directional_scores": metadata.get("directional_scores", {}),
                "smc_rejection_impact": metadata.get("smc_rejection_impact", {}),
            },
        }

    def _event(self, decision: Any, current: Dict[str, Any], previous: Optional[Dict[str, Any]], event_type: str, severity: str, alert: bool, reasons: List[str]) -> ChartIntelligenceEvent:
        msg = f"{getattr(decision, 'instrument', 'UNKNOWN')} {event_type}: {current['final_direction']} score={current['chart_score']} pattern={current['primary_pattern']}"
        return ChartIntelligenceEvent(
            event_id=f"CE-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}",
            timestamp=datetime.now().isoformat(),
            schema_version=str(getattr(decision, "schema_version", "7.2.0")),
            decision_id=str(getattr(decision, "decision_id", "NO_DECISION")),
            trade_id="NO_TRADE",
            snapshot_id=str(getattr(decision, "market_snapshot_id", "NO_SNAPSHOT")),
            instrument=str(getattr(decision, "instrument", "UNKNOWN")),
            event_type=event_type,
            severity=severity,
            alert=bool(alert),
            dashboard_popup=bool(alert and self.dashboard_popup_enabled and self._severity_allows(severity, self.min_popup_severity)),
            telegram_notify=bool(alert and self.telegram_notify_enabled and self._severity_allows(severity, self.min_telegram_severity)),
            final_direction=current["final_direction"],
            previous_direction=str(previous.get("final_direction", "NONE") if previous else "NONE"),
            chart_score=current["chart_score"],
            previous_chart_score=_safe_float(previous.get("chart_score", 0) if previous else 0),
            score_change=round(current["chart_score"] - _safe_float(previous.get("chart_score", 0) if previous else 0), 2),
            confidence=current["confidence"],
            mtf_alignment_score=current["mtf_alignment_score"],
            approved=current["approved"],
            primary_pattern=current["primary_pattern"],
            primary_pattern_group=current["primary_pattern_group"],
            primary_pattern_timeframe=current["primary_pattern_timeframe"],
            primary_pattern_direction=current["primary_pattern_direction"],
            primary_pattern_confidence=current["primary_pattern_confidence"],
            invalidation_level=current["invalidation_level"],
            target_level=current["target_level"],
            smc_mode=current["smc_mode"],
            smc_bias=current["smc_bias"],
            smc_score_adjustment=current["smc_score_adjustment"],
            smc_hard_reject_flag=current["smc_hard_reject_flag"],
            smc_major_conflict_direction=current["smc_major_conflict_direction"],
            smc_conflict_score=current["smc_conflict_score"],
            reason="; ".join(reasons),
            message=msg,
            metadata_json=json_dumps(current.get("metadata_preview", {})),
        )

    def _severity_allows(self, severity: str, minimum: str) -> bool:
        order = {"DEBUG": 0, "INFO": 1, "WARN": 2, "WARNING": 2, "ERROR": 3, "FATAL": 4, "CRITICAL": 4, "EMERGENCY": 5}
        return order.get(str(severity).upper(), 1) >= order.get(str(minimum).upper(), 1)


def json_dumps(value: Any) -> str:
    import json
    return json.dumps(value, ensure_ascii=False, default=str, sort_keys=True)
