from __future__ import annotations
from typing import Any, Dict
from .models import ManagedPosition


class TrailingStopManager:
    """Dynamic trailing-stop manager supporting points, percent and R-multiple locking."""
    def __init__(self, settings: Any):
        self.enabled = bool(settings.get("partial_exit.trailing.enabled", True)) if settings else True
        self.mode = str(settings.get("partial_exit.trailing.mode", "POINTS")).upper() if settings else "POINTS"
        self.points = float(settings.get("partial_exit.trailing.points", 20.0)) if settings else 20.0
        self.percent = float(settings.get("partial_exit.trailing.percent", 15.0)) if settings else 15.0
        self.lock_r_multiple = float(settings.get("partial_exit.trailing.lock_r_multiple", 0.5)) if settings else 0.5

    def update(self, position: ManagedPosition, current_price: float | None = None, context: Dict | None = None) -> Dict[str, object]:
        if not self.enabled:
            return {"updated": False, "reason": "Trailing disabled"}
        context = context or {}
        old = position.trailing_stop
        price = float(current_price or context.get("entry_underlying_price") or position.entry_price or 0.0)
        if self.mode == "PERCENT":
            proposed = price * (1 - self.percent / 100.0)
        elif self.mode == "R_MULTIPLE":
            proposed = position.entry_price + max(position.risk_per_unit, 0.0) * self.lock_r_multiple
        else:
            proposed = price - self.points
        if position.trailing_stop is None:
            position.trailing_stop = round(proposed, 4)
        else:
            position.trailing_stop = round(max(position.trailing_stop, proposed), 4)
        position.lifecycle_flags["trailing_active"] = True
        return {"updated": old != position.trailing_stop, "old_trailing_stop": old, "new_trailing_stop": position.trailing_stop, "mode": self.mode}
