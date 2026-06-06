from __future__ import annotations

from typing import Any, Dict, List
import queue
import threading

from optionedge_ai.config.settings import Settings
from .alert_audit_logger import AlertAuditLogger
from .console_notifier import ConsoleNotifier
from .notification_models import NotificationDeliveryResult, NotificationEnvelope
from .notification_policy import ChannelPolicy, NotificationPolicy
from .notification_rate_limiter import NotificationRateLimiter
from .telegram_notifier import TelegramNotifier, TelegramNotifierConfig
from .telegram_alert_intelligence import TelegramAlertIntelligence
try:
    from optionedge_ai.chart_snapshot import ChartSnapshotGenerator
except Exception:  # chart snapshot support is optional at import time
    ChartSnapshotGenerator = None

_PLACEHOLDER_VALUES = {
    "",
    "PUT_YOUR_TELEGRAM_BOT_TOKEN_HERE",
    "PUT_YOUR_TELEGRAM_CHAT_ID_HERE",
    "YOUR_BOT_TOKEN",
    "YOUR_CHAT_ID",
}


def _is_real_value(value: Any) -> bool:
    return str(value or "").strip() not in _PLACEHOLDER_VALUES


class NotificationRouter:
    """Routes AlertManager records to console, Telegram and CSV/SQLite audit logs.

    v11.28.10 fix:
    - Supports both new config path `notifications.telegram` and legacy/simple
      top-level `telegram` config that many local users naturally add.
    - If `notifications.telegram` still contains placeholders but top-level
      `telegram` contains real credentials, the top-level credentials win.
    - Exposes safe runtime diagnostics so dashboard/console can explain why
      Telegram did or did not send, instead of failing silently.
    """

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        cfg = settings.get("notifications", {}) or {}
        self.telegram_test_mode = bool(cfg.get("telegram_test_mode", False))
        self.telegram_intelligence = TelegramAlertIntelligence(cfg.get("telegram_alert_intelligence", {}) or {})
        snap_cfg = cfg.get("telegram_chart_snapshots", {}) or settings.get("telegram_chart_snapshots", {}) or {}
        self.chart_snapshot_generator = None
        if bool(snap_cfg.get("enabled", True)) and ChartSnapshotGenerator is not None:
            self.chart_snapshot_generator = ChartSnapshotGenerator(
                output_dir=str(snap_cfg.get("output_dir", "data/snapshots/telegram")),
                width=int(snap_cfg.get("width", 1280)),
                height=int(snap_cfg.get("height", 720)),
            )
        self.policy = NotificationPolicy.from_config({
            "enabled": cfg.get("enabled", True),
            "global_min_severity": "DEBUG" if self.telegram_test_mode else cfg.get("global_min_severity", "WARNING"),
            "muted_categories": [] if self.telegram_test_mode else cfg.get("muted_categories", []),
            "enabled_categories": [] if self.telegram_test_mode else cfg.get("enabled_categories", []),
        })
        rate_cfg = cfg.get("rate_limits", {}) or {}
        self.rate_limiter = NotificationRateLimiter(
            int(rate_cfg.get("max_per_minute", 120 if bool(cfg.get("telegram_test_mode", False)) else 12)),
            int(rate_cfg.get("suppress_duplicate_seconds", 0 if bool(cfg.get("telegram_test_mode", False)) else 90)),
        )
        console_cfg = cfg.get("console", {}) or {}
        telegram_cfg = self._resolve_telegram_config(cfg, settings)
        self.telegram_cfg_source = str(telegram_cfg.pop("__source", "notifications.telegram"))
        self.telegram_async_enabled = bool(telegram_cfg.get("async_delivery_enabled", True))
        self.telegram_async_non_critical_only = bool(telegram_cfg.get("async_non_critical_only", True))
        self.telegram_force_sync_categories = {str(x).upper() for x in (telegram_cfg.get("force_sync_categories", []) or [])}
        self._telegram_queue: "queue.Queue[tuple[NotificationEnvelope, str]]" = queue.Queue(maxsize=int(telegram_cfg.get("async_queue_maxsize", 500)))
        self._telegram_worker_started = False
        self._telegram_worker_lock = threading.Lock()
        self.console_policy = ChannelPolicy.from_config(console_cfg, cfg.get("global_min_severity", "WARNING"))
        if self.telegram_test_mode:
            self.telegram_policy = ChannelPolicy(enabled=bool(telegram_cfg.get("enabled", False)), min_severity="DEBUG", categories=())
        else:
            # The old default was ERROR, which caused WARNING chart/trade alerts to
            # look like Telegram was broken. Default to global min severity unless
            # telegram.min_severity is explicitly configured.
            self.telegram_policy = ChannelPolicy.from_config(
                telegram_cfg,
                str(cfg.get("global_min_severity", "WARNING")),
            )
        self.console = ConsoleNotifier(enabled=bool(console_cfg.get("enabled", True)))
        self.telegram = TelegramNotifier(TelegramNotifierConfig(
            enabled=bool(telegram_cfg.get("enabled", False)),
            bot_token=str(telegram_cfg.get("bot_token", "") or "").strip(),
            chat_id=str(telegram_cfg.get("chat_id", "") or "").strip(),
            timeout_seconds=float(telegram_cfg.get("timeout_seconds", 8)),
            parse_mode=str(telegram_cfg.get("parse_mode", "") or ""),
            disable_web_page_preview=bool(telegram_cfg.get("disable_web_page_preview", True)),
            ssl_verify=bool(telegram_cfg.get("ssl_verify", True)),
            use_certifi=bool(telegram_cfg.get("use_certifi", True)),
            ca_bundle_path=str(telegram_cfg.get("ca_bundle_path", "") or "").strip(),
        ))
        audit_cfg = cfg.get("alert_logger", {}) or {}
        self.audit = AlertAuditLogger(
            enabled=bool(audit_cfg.get("enabled", True)),
            channels=audit_cfg.get("channels", ["CSV"]),
            csv_path=str(audit_cfg.get("csv_path", "data/logs/alert_audit")),
            db_url=str(audit_cfg.get("db_url", settings.get("storage.db.url", "sqlite:///data/optionedge_ai.db"))),
        )
        self.last_results: List[NotificationDeliveryResult] = []
        self.last_policy_status: str = "not_published_yet"

    def _resolve_telegram_config(self, cfg: Dict[str, Any], settings: Settings) -> Dict[str, Any]:
        nested = dict(cfg.get("telegram", {}) or {})
        legacy = dict(settings.get("telegram", {}) or {})

        nested_has_real_token = _is_real_value(nested.get("bot_token"))
        nested_has_real_chat = _is_real_value(nested.get("chat_id"))
        legacy_has_real_token = _is_real_value(legacy.get("bot_token"))
        legacy_has_real_chat = _is_real_value(legacy.get("chat_id"))

        if legacy and (not nested or (legacy_has_real_token and legacy_has_real_chat and not (nested_has_real_token and nested_has_real_chat))):
            merged = {**nested, **legacy}
            merged["__source"] = "telegram(top-level legacy/simple config)"
            return merged

        nested["__source"] = "notifications.telegram"
        return nested

    def _is_critical_telegram_event(self, envelope: NotificationEnvelope) -> bool:
        category = str(envelope.category or "").upper()
        severity = str(envelope.severity or "").upper()
        if severity in {"FATAL", "CRITICAL"}:
            return True
        if category in self.telegram_force_sync_categories:
            return True
        return False

    def _start_telegram_worker(self) -> None:
        if self._telegram_worker_started:
            return
        with self._telegram_worker_lock:
            if self._telegram_worker_started:
                return
            worker = threading.Thread(target=self._telegram_worker_loop, name="OptionEdgeTelegramAsync", daemon=True)
            worker.start()
            self._telegram_worker_started = True

    def _telegram_worker_loop(self) -> None:
        while True:
            envelope, image_path = self._telegram_queue.get()
            try:
                if image_path:
                    result = self.telegram.send_photo(envelope, image_path)
                else:
                    result = self.telegram.send(envelope)
                self.last_results = [result]
            except Exception:
                pass
            finally:
                try:
                    self._telegram_queue.task_done()
                except Exception:
                    pass

    def _send_or_enqueue_telegram(self, envelope: NotificationEnvelope, image_path: str = "") -> NotificationDeliveryResult:
        if self.telegram_async_enabled and not (self.telegram_async_non_critical_only and self._is_critical_telegram_event(envelope)):
            try:
                self._start_telegram_worker()
                self._telegram_queue.put_nowait((envelope, image_path or ""))
                return NotificationDeliveryResult("TELEGRAM", True, True, "queued_async")
            except queue.Full:
                return NotificationDeliveryResult("TELEGRAM", True, False, "async_queue_full")
        if image_path:
            return self.telegram.send_photo(envelope, image_path)
        return self.telegram.send(envelope)

    def diagnostics(self) -> Dict[str, Any]:
        token = self.telegram.config.bot_token
        chat = self.telegram.config.chat_id
        return {
            "notifications_enabled": self.policy.enabled,
            "global_min_severity": self.policy.global_min_severity,
            "telegram_enabled": self.telegram.config.enabled,
            "telegram_config_source": self.telegram_cfg_source,
            "telegram_min_severity": self.telegram_policy.min_severity,
            "telegram_categories": list(self.telegram_policy.categories),
            "telegram_bot_token_present": _is_real_value(token),
            "telegram_chat_id_present": _is_real_value(chat),
            "telegram_bot_token_masked": (token[:6] + "..." + token[-4:]) if _is_real_value(token) and len(token) > 12 else "",
            "telegram_chat_id_masked": (chat[:3] + "..." + chat[-3:]) if _is_real_value(chat) and len(chat) > 6 else "",
            "telegram_test_mode": self.telegram_test_mode,
            "last_policy_status": self.last_policy_status,
            "last_results": [r.__dict__ for r in self.last_results],
        }

    def publish(self, alert_record: Any) -> List[NotificationDeliveryResult]:
        envelope = NotificationEnvelope.from_alert_record(alert_record)
        results: List[NotificationDeliveryResult] = []
        policy_status = "delivered"

        if not self.policy.should_deliver(envelope.severity, envelope.category):
            policy_status = "suppressed_by_global_policy"
            self.last_results = results
            self.last_policy_status = policy_status
            self.audit.log(envelope, results, policy_status)
            return results

        allowed, reason = self.rate_limiter.allow(envelope)
        if not allowed:
            policy_status = reason
            self.last_results = results
            self.last_policy_status = policy_status
            self.audit.log(envelope, results, policy_status)
            return results

        if self.console_policy.allows(envelope.severity, envelope.category):
            results.append(self.console.send(envelope))
        if self.telegram_policy.allows(envelope.severity, envelope.category):
            ai = self.telegram_intelligence.evaluate(envelope)
            if ai.approved:
                image_path = envelope.metadata.get("chart_image_path") or envelope.metadata.get("image_path") or envelope.metadata.get("snapshot_image_path")
                if ai.should_send_image and not image_path and self.chart_snapshot_generator is not None:
                    candles = envelope.metadata.get("candles") or envelope.metadata.get("ohlc") or envelope.metadata.get("chart_candles")
                    if isinstance(candles, list) and candles:
                        snap = self.chart_snapshot_generator.generate(
                            symbol=envelope.metadata.get("instrument") or envelope.metadata.get("symbol") or "UNKNOWN",
                            candles=candles,
                            event_type=envelope.category,
                            entry=envelope.metadata.get("entry_price") or envelope.metadata.get("entry"),
                            stop_loss=envelope.metadata.get("stop_loss") or envelope.metadata.get("sl"),
                            target=envelope.metadata.get("target") or envelope.metadata.get("take_profit"),
                            pattern_events=envelope.metadata.get("pattern_events") or envelope.metadata.get("chart_events"),
                            timeframe=str(envelope.metadata.get("timeframe") or "5m"),
                            caption=envelope.message,
                        )
                        if snap.status == "OK":
                            image_path = snap.image_path
                if ai.should_send_image and image_path:
                    results.append(self._send_or_enqueue_telegram(envelope, str(image_path)))
                else:
                    results.append(self._send_or_enqueue_telegram(envelope, ""))
            else:
                policy_status = "telegram_suppressed_by_alert_intelligence:" + ai.reason

        if not results:
            policy_status = "no_channel_matched"
        elif any(not r.success for r in results):
            policy_status = "delivered_with_channel_errors"
        self.last_results = results
        self.last_policy_status = policy_status
        self.audit.log(envelope, results, policy_status)
        return results
