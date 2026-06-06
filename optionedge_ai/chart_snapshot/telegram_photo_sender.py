from __future__ import annotations
from pathlib import Path
from typing import Any

class TelegramPhotoSender:
    """Thin adapter that sends an actual image through TelegramNotifier.

    The path is never user-facing; it is only passed internally to sendPhoto.
    """
    def __init__(self, notifier: Any) -> None:
        self.notifier = notifier
    def send(self, envelope: Any, image_path: str):
        path = Path(str(image_path))
        if not path.exists() or not path.is_file():
            return self.notifier.send(envelope)
        return self.notifier.send_photo(envelope, str(path))
