from __future__ import annotations
from typing import Iterable, Dict, Any
from optionedge_ai.common.numerics import safe_float

class ConsecutiveLossGuard:
    def evaluate(self, pnl_sequence: Iterable[float], max_consecutive_losses: int = 3) -> Dict[str, Any]:
        streak=max_streak=0
        for p in pnl_sequence:
            if safe_float(p)<0: streak+=1; max_streak=max(max_streak,streak)
            else: streak=0
        blocked=streak>=max_consecutive_losses
        return {"blocked":blocked,"current_loss_streak":streak,"max_loss_streak":max_streak,"reason":"CONSECUTIVE_LOSS_LIMIT" if blocked else "OK"}
