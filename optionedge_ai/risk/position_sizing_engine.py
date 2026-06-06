from __future__ import annotations
from dataclasses import dataclass, asdict
from math import floor
from typing import Any, Dict
from optionedge_ai.common.numerics import safe_float

@dataclass
class PositionSizeResult:
    quantity:int; lots:int; risk_amount:float; capital_at_risk_pct:float; capped:bool; reason:str
    def to_dict(self): return asdict(self)

class PositionSizingEngine:
    def size(self, capital: float, entry_price: float, stop_price: float, lot_size: int, max_trade_risk_pct: float = 0.25, max_lots: int = 1) -> PositionSizeResult:
        capital=safe_float(capital); risk_per_unit=abs(safe_float(entry_price)-safe_float(stop_price)); lot_size=max(1,int(lot_size or 1))
        budget=capital*safe_float(max_trade_risk_pct)/100.0
        if capital<=0 or risk_per_unit<=0: return PositionSizeResult(0,0,0,0,True,"INVALID_CAPITAL_OR_STOP")
        lots=floor(budget/(risk_per_unit*lot_size)); capped=False
        if lots>max_lots: lots=max_lots; capped=True
        qty=max(0,lots*lot_size); risk=qty*risk_per_unit
        return PositionSizeResult(qty,lots,round(risk,2),round((risk/capital*100) if capital else 0,4),capped,"OK" if qty else "SIZE_ZERO")
