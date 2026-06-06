from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List

@dataclass
class DepthContext:
    bid_ask_imbalance: float = 0.0
    depth_score: float = 50.0
    liquidity_warning: bool = False
    reasons: List[str] = field(default_factory=list)

class MarketDepthAnalyzer:
    def analyze(self, rows: List[Dict[str, Any]]) -> DepthContext:
        bid_qty = sum(float(r.get('bid_qty', r.get('buy_quantity', 0)) or 0) for r in rows)
        ask_qty = sum(float(r.get('ask_qty', r.get('sell_quantity', 0)) or 0) for r in rows)
        denom = max(1.0, bid_qty + ask_qty)
        imb = (bid_qty - ask_qty) / denom
        score = max(0.0, min(100.0, 50.0 + imb * 45.0))
        reasons = [f'Depth imbalance {imb:+.2f}']
        return DepthContext(round(imb, 4), round(score, 2), denom < 1000, reasons)
