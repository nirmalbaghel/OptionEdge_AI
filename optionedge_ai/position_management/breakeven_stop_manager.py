from __future__ import annotations
from typing import Any, Dict
from .models import ManagedPosition, ExitAction


class BreakevenStopManager:
    """Moves the remaining position stop to breakeven after scale-out milestones."""
    def __init__(self, settings: Any):
        self.buffer_points = float(settings.get("partial_exit.breakeven.buffer_points", 0.0)) if settings else 0.0
        self.use_cost_buffer = bool(settings.get("partial_exit.breakeven.include_cost_buffer", True)) if settings else True

    def apply(self, position: ManagedPosition, action: ExitAction) -> Dict[str, Any]:
        if action.move_remaining_sl_to != "BREAKEVEN":
            return {"applied": False, "reason": "No breakeven move requested"}
        old = position.current_stop if position.current_stop is not None else position.stop_loss
        new_stop = position.entry_price + self.buffer_points
        position.current_stop = round(new_stop, 4)
        position.breakeven_armed = True
        return {"applied": True, "old_stop": old, "new_stop": position.current_stop, "reason": "Remaining stop moved to breakeven"}
