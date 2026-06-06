from __future__ import annotations
from datetime import datetime, timedelta
from typing import Dict, Any, Optional

class TradeCooldownManager:
    def __init__(self): self._last: Dict[str, datetime] = {}
    def mark_trade(self, key: str, timestamp: Optional[datetime] = None): self._last[key]=timestamp or datetime.now()
    def evaluate(self, key: str, cooldown_seconds: int = 300) -> Dict[str, Any]:
        last=self._last.get(key)
        if not last: return {"blocked":False,"reason":"OK","remaining_seconds":0}
        remaining=(last+timedelta(seconds=cooldown_seconds)-datetime.now()).total_seconds()
        return {"blocked":remaining>0,"reason":"TRADE_COOLDOWN_ACTIVE" if remaining>0 else "OK","remaining_seconds":max(0,int(remaining))}
