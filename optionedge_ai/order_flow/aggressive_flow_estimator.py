from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List

@dataclass
class AggressiveFlowContext:
    aggressive_buy_score: float
    aggressive_sell_score: float
    flow_bias: str
    reasons: List[str] = field(default_factory=list)

class AggressiveFlowEstimator:
    def analyze(self, ticks: List[Dict[str, Any]]) -> AggressiveFlowContext:
        if len(ticks) < 2:
            return AggressiveFlowContext(50, 50, 'NEUTRAL', ['Insufficient tick history'])
        up_vol = down_vol = 0.0
        prev = float(ticks[0].get('last_price', ticks[0].get('close', 0)) or 0)
        for t in ticks[1:]:
            price = float(t.get('last_price', t.get('close', prev)) or prev)
            vol = float(t.get('volume', t.get('last_traded_quantity', 1)) or 1)
            if price >= prev: up_vol += vol
            else: down_vol += vol
            prev = price
        total = max(1.0, up_vol + down_vol)
        buy = round(up_vol / total * 100, 2); sell = round(down_vol / total * 100, 2)
        bias = 'BUYING' if buy >= 58 else 'SELLING' if sell >= 58 else 'NEUTRAL'
        return AggressiveFlowContext(buy, sell, bias, [f'Up-tick volume {buy:.1f}%, down-tick volume {sell:.1f}%'])
