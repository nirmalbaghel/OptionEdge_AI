from __future__ import annotations

import ssl
from typing import Any, Optional


def build_telegram_ssl_context(config: Any = None) -> Optional[ssl.SSLContext]:
    """Return a safe SSL context for Telegram HTTPS calls.

    Windows/Python installations sometimes fail with CERTIFICATE_VERIFY_FAILED
    even when the Telegram token/chat_id are correct. This helper prefers the
    certifi CA bundle when available while keeping certificate verification ON.

    Config flags supported:
      ssl_verify: bool = True
      use_certifi: bool = True
      ca_bundle_path: str = ''

    Never disables verification unless ssl_verify is explicitly set to false.
    """
    def get_value(name: str, default: Any) -> Any:
        if isinstance(config, dict):
            return config.get(name, default)
        return getattr(config, name, default) if config is not None else default

    ssl_verify = bool(get_value('ssl_verify', True))
    if not ssl_verify:
        # Explicit opt-out only. Keep this available for emergency local diagnostics,
        # but production config should leave ssl_verify=true.
        return ssl._create_unverified_context()

    ca_bundle_path = str(get_value('ca_bundle_path', '') or '').strip()
    if ca_bundle_path:
        return ssl.create_default_context(cafile=ca_bundle_path)

    use_certifi = bool(get_value('use_certifi', True))
    if use_certifi:
        try:
            import certifi  # type: ignore
            return ssl.create_default_context(cafile=certifi.where())
        except Exception:
            pass

    return ssl.create_default_context()
