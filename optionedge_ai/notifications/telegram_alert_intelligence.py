from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, time
from typing import Any, Dict, Iterable, Tuple

HIGH_VALUE_CATEGORIES = {
    "TRADE_EXECUTED", "TRADE_EXECUTION", "TRADE_EXITED", "TRADE_SETUP_FORMING",
    "MARKET_TRADE_WORTHY", "TRADE_REJECTED_EXPLAINED", "TRADE_DECISION_NO_TRADE",
    "OPEN_TRADE_HEALTH_CHANGED", "PROTECTION_VERIFICATION_FAILED",
    "BROKER_RECONCILIATION_FAILED", "BROKER_DESYNC", "DATA_TRUTH_BLOCK", "POST_CAPITAL_DATA_TRUTH",
    "VOLATILITY_REGIME_SHIFT", "STRATEGY_EDGE_DOWNGRADE", "KILL_SWITCH_TRIGGERED",
    "SMART_EXECUTION_BLOCK", "EXECUTION_QUALITY_DEGRADED", "DAILY_SUMMARY",
    "CAPITAL_REJECTED", "POST_CAPITAL_LOT_SIZE_VALIDATION", "TRADE_CONFIRMATION_REJECTED",
}
LOW_VALUE_STARTUP_CATEGORIES = {"SYSTEM_STARTUP", "TELEGRAM_TEST", "STARTUP_ROUTE_VERIFICATION", "DIAGNOSTIC"}
CRITICAL_CATEGORIES = {"BROKER_DESYNC", "BROKER_RECONCILIATION_FAILED", "KILL_SWITCH_TRIGGERED", "PROTECTION_VERIFICATION_FAILED", "DATA_TRUTH_BLOCK", "POST_CAPITAL_DATA_TRUTH", "SMART_EXECUTION_BLOCK"}
IMAGE_CATEGORIES = {"TRADE_EXECUTED", "TRADE_EXITED", "TRADE_SETUP_FORMING", "MARKET_TRADE_WORTHY", "CHART_PATTERN", "CANDLE_PATTERN"}


@dataclass(frozen=True)
class AlertIntelligenceDecision:
    approved: bool
    reason: str
    category: str
    severity: str
    should_send_image: bool = False
    normalized_category: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class TelegramAlertIntelligence:
    """Suppresses Telegram spam and routes only high-value state-change alerts."""

    def __init__(self, cfg: Dict[str, Any] | None = None) -> None:
        self.cfg = cfg or {}
        self.allowed = set(str(x).upper() for x in self.cfg.get("high_value_categories", []) or HIGH_VALUE_CATEGORIES)
        self.muted = set(str(x).upper() for x in self.cfg.get("muted_categories", []) or LOW_VALUE_STARTUP_CATEGORIES)
        self.image_categories = set(str(x).upper() for x in self.cfg.get("image_categories", []) or IMAGE_CATEGORIES)
        self.market_hours_only = bool(self.cfg.get("market_hours_only", True))
        self.allow_critical_anytime = bool(self.cfg.get("critical_anytime", True))

    def evaluate(self, envelope: Any) -> AlertIntelligenceDecision:
        category = str(getattr(envelope, "category", "") or "GENERAL").upper()
        severity = str(getattr(envelope, "severity", "INFO") or "INFO").upper()
        metadata = dict(getattr(envelope, "metadata", {}) or {})
        purpose = str(metadata.get("purpose", "")).upper()
        if category in self.muted or "STARTUP" in category or "TEST" in category or purpose == "STARTUP_ROUTE_VERIFICATION":
            return AlertIntelligenceDecision(False, "startup/test/diagnostic Telegram spam suppressed", category, severity, False, category, metadata)
        if category not in self.allowed and severity not in {"FATAL", "CRITICAL", "ERROR"}:
            return AlertIntelligenceDecision(False, f"category {category} is not high-value for Telegram", category, severity, False, category, metadata)
        if self.market_hours_only and category not in CRITICAL_CATEGORIES and severity not in {"FATAL", "CRITICAL", "ERROR"}:
            if not self._is_market_time():
                return AlertIntelligenceDecision(False, "non-critical trading alert suppressed outside market hours", category, severity, False, category, metadata)
        should_image = category in self.image_categories and bool(metadata.get("chart_image_path") or metadata.get("image_path") or metadata.get("snapshot_image_path"))
        return AlertIntelligenceDecision(True, "approved high-value alert", category, severity, should_image, category, metadata)

    def _is_market_time(self) -> bool:
        # Local machine is expected to run in IST for this private trading tool.
        now = datetime.now().time()
        start = time(9, 0)
        end = time(15, 45)
        return start <= now <= end
