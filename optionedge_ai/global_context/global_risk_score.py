from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, Dict, List
from .gift_nifty_context import GiftNiftyContext
from .us_market_context import USMarketContext
from .crude_oil_context import CrudeOilContext
from .dollar_index_context import DollarIndexContext
from .bond_yield_context import BondYieldContext
from .india_vix_context import IndiaVixContext

@dataclass
class GlobalContextSnapshot:
    global_bias: str
    global_risk_score: float
    trade_permission: str
    signals: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    reasons: List[str] = field(default_factory=list)

class GlobalRiskScoreEngine:
    def __init__(self, cfg: Dict[str, Any] | None = None):
        cfg = cfg or {}
        self.gift = GiftNiftyContext(cfg.get('gift_nifty_path'))
        self.us = USMarketContext(cfg.get('us_market_path'))
        self.crude = CrudeOilContext(cfg.get('crude_oil_path'))
        self.dxy = DollarIndexContext(cfg.get('dollar_index_path'))
        self.bond = BondYieldContext(cfg.get('bond_yield_path'))
        self.vix = IndiaVixContext(cfg.get('india_vix_path'))
        self.weights = cfg.get('weights', {'gift': .28, 'us': .18, 'crude': .12, 'dxy': .12, 'bond': .12, 'vix': .18})

    def snapshot(self) -> GlobalContextSnapshot:
        sigs = {'gift': self.gift.snapshot(), 'us': self.us.snapshot(), 'crude': self.crude.snapshot(), 'dxy': self.dxy.snapshot(), 'bond': self.bond.snapshot(), 'vix': self.vix.snapshot()}
        score = 0.0; total = 0.0
        for k, s in sigs.items():
            w = float(self.weights.get(k, 0.0)); score += s.score * w; total += w
        score = round(score / total if total else 50.0, 2)
        bias = 'RISK_ON' if score >= 58 else 'RISK_OFF' if score <= 42 else 'NEUTRAL'
        permission = 'ALLOW' if 35 <= score <= 75 else 'REDUCE_SIZE' if 25 <= score < 35 or 75 < score <= 85 else 'BLOCK_HIGH_RISK'
        reasons = [f'{k}:{s.bias} {s.change_pct:+.2f}%' for k, s in sigs.items()]
        return GlobalContextSnapshot(bias, score, permission, {k: s.__dict__ for k, s in sigs.items()}, reasons)
