from __future__ import annotations

import json
import urllib.parse
import urllib.request
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, Dict, Any

from .notification_models import NotificationDeliveryResult, NotificationEnvelope
from .notification_template_engine import NotificationTemplateEngine
from .telegram_ssl import build_telegram_ssl_context


@dataclass(frozen=True)
class TelegramNotifierConfig:
    enabled: bool
    bot_token: str
    chat_id: str
    timeout_seconds: float = 5.0
    parse_mode: str = ""
    disable_web_page_preview: bool = True
    ssl_verify: bool = True
    use_certifi: bool = True
    ca_bundle_path: str = ""


class TelegramNotifier:
    """Telegram Bot API notifier using only Python standard library.

    Config-file credentials are supported because OptionEdge_AI is a private
    single-user local tool in this setup. Keep the config file private and never
    commit it to a public repository.
    """

    channel_name = "TELEGRAM"

    def __init__(self, config: TelegramNotifierConfig) -> None:
        self.config = config
        self.templates = NotificationTemplateEngine()


    def _post_form(self, method: str, payload: Dict[str, Any]) -> NotificationDeliveryResult:
        url = f"https://api.telegram.org/bot{self.config.bot_token}/{method}"
        data = urllib.parse.urlencode(payload).encode("utf-8")
        req = urllib.request.Request(url, data=data, method="POST")
        ssl_context = build_telegram_ssl_context(self.config)
        with urllib.request.urlopen(req, timeout=self.config.timeout_seconds, context=ssl_context) as resp:
            body = resp.read().decode("utf-8", errors="replace")
            ok = 200 <= int(resp.status) < 300
            try:
                parsed = json.loads(body)
                ok = ok and bool(parsed.get("ok", False))
                status = "sent" if ok else f"telegram_not_ok:{parsed.get('description', 'unknown')}"
            except Exception:
                status = "sent" if ok else "telegram_http_error"
            return NotificationDeliveryResult(self.channel_name, True, ok, status, response_code=int(resp.status))

    def send_photo(self, envelope: NotificationEnvelope, image_path: str) -> NotificationDeliveryResult:
        if not self.config.enabled:
            return NotificationDeliveryResult(self.channel_name, False, True, "disabled")
        if not self.config.bot_token or not self.config.chat_id:
            return NotificationDeliveryResult(self.channel_name, False, False, "missing_telegram_config", "bot_token/chat_id missing")
        path = Path(str(image_path))
        if not path.exists() or not path.is_file():
            return self.send(envelope)
        # Standard library multipart upload to Telegram sendPhoto.
        boundary = "----OptionEdgeAIBoundary"
        caption = self.templates.render_text(envelope)[:1024]
        fields = {"chat_id": self.config.chat_id, "caption": caption}
        if self.config.parse_mode:
            fields["parse_mode"] = self.config.parse_mode
        body = bytearray()
        for k, v in fields.items():
            body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        body.extend(f"--{boundary}\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"{path.name}\"\r\nContent-Type: {mime}\r\n\r\n".encode("utf-8"))
        body.extend(path.read_bytes())
        body.extend(f"\r\n--{boundary}--\r\n".encode("utf-8"))
        try:
            url = f"https://api.telegram.org/bot{self.config.bot_token}/sendPhoto"
            req = urllib.request.Request(url, data=bytes(body), method="POST", headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
            ssl_context = build_telegram_ssl_context(self.config)
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds, context=ssl_context) as resp:
                text = resp.read().decode("utf-8", errors="replace")
                parsed = json.loads(text)
                ok = 200 <= int(resp.status) < 300 and bool(parsed.get("ok", False))
                return NotificationDeliveryResult(self.channel_name, True, ok, "sent_photo" if ok else f"telegram_not_ok:{parsed.get('description','unknown')}", response_code=int(resp.status))
        except Exception as exc:
            return NotificationDeliveryResult(self.channel_name, True, False, "telegram_photo_exception", str(exc))

    def send(self, envelope: NotificationEnvelope) -> NotificationDeliveryResult:
        if not self.config.enabled:
            return NotificationDeliveryResult(self.channel_name, False, True, "disabled")
        if not self.config.bot_token or not self.config.chat_id:
            return NotificationDeliveryResult(self.channel_name, False, False, "missing_telegram_config", "bot_token/chat_id missing")
        try:
            url = f"https://api.telegram.org/bot{self.config.bot_token}/sendMessage"
            payload = {
                "chat_id": self.config.chat_id,
                "text": self.templates.render_text(envelope),
                "disable_web_page_preview": self.config.disable_web_page_preview,
            }
            if self.config.parse_mode:
                payload["parse_mode"] = self.config.parse_mode
            data = urllib.parse.urlencode(payload).encode("utf-8")
            req = urllib.request.Request(url, data=data, method="POST")
            ssl_context = build_telegram_ssl_context(self.config)
            with urllib.request.urlopen(req, timeout=self.config.timeout_seconds, context=ssl_context) as resp:
                body = resp.read().decode("utf-8", errors="replace")
                ok = 200 <= int(resp.status) < 300
                # Telegram may return HTTP 200 with ok=false in JSON.
                try:
                    parsed = json.loads(body)
                    ok = ok and bool(parsed.get("ok", False))
                    status = "sent" if ok else f"telegram_not_ok:{parsed.get('description', 'unknown')}"
                except Exception:
                    status = "sent" if ok else "telegram_http_error"
                return NotificationDeliveryResult(self.channel_name, True, ok, status, response_code=int(resp.status))
        except Exception as exc:
            return NotificationDeliveryResult(self.channel_name, True, False, "telegram_exception", str(exc))
