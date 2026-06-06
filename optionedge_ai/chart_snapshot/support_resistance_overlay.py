from __future__ import annotations
from typing import Any, Dict, List

def _f(v: Any, default: float=0.0)->float:
    try: return float(v)
    except Exception: return default

class SupportResistanceOverlay:
    def detect(self, candles: List[Dict[str, Any]], lookback: int = 30) -> Dict[str, float]:
        rows = candles[-lookback:] if candles else []
        highs = [_f(r.get("high")) for r in rows if _f(r.get("high")) > 0]
        lows = [_f(r.get("low")) for r in rows if _f(r.get("low")) > 0]
        if not highs or not lows:
            return {"support": 0.0, "resistance": 0.0}
        return {"support": round(min(lows), 2), "resistance": round(max(highs), 2)}
