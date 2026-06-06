from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List

@dataclass
class MarketProfileSnapshot:
    poc: float = 0.0
    value_area_high: float = 0.0
    value_area_low: float = 0.0
    profile_state: str = 'UNKNOWN'
    score: float = 50.0
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class MarketProfileEngine:
    """Lightweight TPO/volume-profile proxy using OHLCV candles.

    Uses price buckets weighted by volume to estimate POC and value area. It is
    broker/data-vendor agnostic and suitable for intraday confirmation.
    """
    def snapshot(self, candles: List[Dict[str, Any]], bucket_size: float = 50.0) -> MarketProfileSnapshot:
        if not candles:
            return MarketProfileSnapshot(reasons=['No candles for market profile'])
        buckets: Dict[float, float] = {}
        for c in candles:
            mid = (float(c.get('high', 0)) + float(c.get('low', 0)) + float(c.get('close', 0))) / 3.0
            bucket = round(mid / bucket_size) * bucket_size
            buckets[bucket] = buckets.get(bucket, 0.0) + float(c.get('volume', 1) or 1)
        total = sum(buckets.values()) or 1.0
        poc = max(buckets, key=buckets.get)
        sorted_b = sorted(buckets.items(), key=lambda x: x[1], reverse=True)
        acc=0.0; selected=[]
        for price, vol in sorted_b:
            selected.append(price); acc += vol
            if acc / total >= .70: break
        vah=max(selected); val=min(selected); last=float(candles[-1].get('close', poc))
        state='ABOVE_VALUE' if last > vah else 'BELOW_VALUE' if last < val else 'INSIDE_VALUE'
        score = 65 if state == 'ABOVE_VALUE' else 35 if state == 'BELOW_VALUE' else 50
        return MarketProfileSnapshot(poc, vah, val, state, score, [f'Price {state}; POC={poc}'], {'buckets': buckets})
