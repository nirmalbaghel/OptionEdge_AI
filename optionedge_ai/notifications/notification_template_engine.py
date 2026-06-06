from __future__ import annotations

from .notification_models import NotificationEnvelope


class NotificationTemplateEngine:
    """Creates compact operator-friendly alert messages."""

    EMOJI = {
        "INFO": "ℹ️",
        "WARN": "⚠️",
        "WARNING": "⚠️",
        "ERROR": "❌",
        "FATAL": "🚨",
        "CRITICAL": "🚨",
        "EMERGENCY": "🛑",
    }

    def render_text(self, envelope: NotificationEnvelope) -> str:
        icon = self.EMOJI.get(envelope.severity.upper(), "🔔")
        lines = [
            f"{icon} OptionEdge_AI Alert",
            f"Severity: {envelope.severity}",
            f"Category: {envelope.category}",
            f"Message: {envelope.message}",
            f"Time: {envelope.timestamp}",
        ]
        if envelope.decision_id != "NO_DECISION":
            lines.append(f"Decision ID: {envelope.decision_id}")
        if envelope.trade_id != "NO_TRADE":
            lines.append(f"Trade ID: {envelope.trade_id}")
        if envelope.snapshot_id != "NO_SNAPSHOT":
            lines.append(f"Snapshot ID: {envelope.snapshot_id}")
        if envelope.metadata:
            # Keep Telegram concise. Full metadata remains in CSV/DB logs.
            # Never show local image/file paths to mobile users; paths are only
            # internal backend inputs for Telegram sendPhoto.
            hidden = {"chart_image_path", "image_path", "snapshot_image_path", "local_path", "file_path"}
            safe_items = [(k, v) for k, v in envelope.metadata.items() if str(k).lower() not in hidden]
            meta_preview = ", ".join(f"{k}={v}" for k, v in safe_items[:5])
            if meta_preview:
                lines.append(f"Meta: {meta_preview}")
        return "\n".join(lines)
