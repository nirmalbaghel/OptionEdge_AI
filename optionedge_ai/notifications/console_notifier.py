from __future__ import annotations

from .notification_models import NotificationDeliveryResult, NotificationEnvelope
from .notification_template_engine import NotificationTemplateEngine


class ConsoleNotifier:
    """Prints important alerts to console without interrupting trading logic."""

    channel_name = "CONSOLE"

    def __init__(self, enabled: bool = True) -> None:
        self.enabled = enabled
        self.templates = NotificationTemplateEngine()

    def send(self, envelope: NotificationEnvelope) -> NotificationDeliveryResult:
        if not self.enabled:
            return NotificationDeliveryResult(self.channel_name, False, True, "disabled")
        try:
            print("\n" + self.templates.render_text(envelope) + "\n", flush=True)
            return NotificationDeliveryResult(self.channel_name, True, True, "printed")
        except Exception as exc:  # defensive: alerting must never break trading flow
            return NotificationDeliveryResult(self.channel_name, True, False, "console_error", str(exc))
