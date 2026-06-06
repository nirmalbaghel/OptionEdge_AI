from __future__ import annotations

from datetime import date, datetime
from typing import Any


class ExpiryAdjustmentDetector:
    def detect(self, rows: list[dict[str, Any]]) -> str:
        expiries = [str(r.get("expiry") or "").strip() for r in rows if str(r.get("expiry") or "").strip()]
        if not expiries:
            return "UNKNOWN"
        for e in expiries:
            try:
                d = datetime.fromisoformat(e[:10]).date()
                if d <= date.today():
                    return "EXPIRY_ADJUSTMENT_RISK"
            except Exception:
                continue
        return "NORMAL"
