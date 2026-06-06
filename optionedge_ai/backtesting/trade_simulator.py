from __future__ import annotations
from typing import Any, Dict, Iterable, List
from optionedge_ai.common.numerics import safe_float
from .slippage_model import SlippageModel
from .brokerage_model import BrokerageModel

class TradeSimulator:
    def __init__(self): self.slippage=SlippageModel(); self.brokerage=BrokerageModel()
    def simulate(self, trades: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
        out=[]
        for t in trades or []:
            qty=abs(int(safe_float(t.get("quantity"),1))); entry=safe_float(t.get("entry_price")); exit=safe_float(t.get("exit_price")); side=str(t.get("side","BUY")).upper()
            raw=(exit-entry)*qty if side=="BUY" else (entry-exit)*qty
            turnover=(entry+exit)*qty; costs=self.brokerage.estimate_options_intraday(turnover,2)
            row=dict(t); row["gross_pnl"]=round(raw,2); row["costs"]=costs; row["net_pnl"]=round(raw-costs,2); out.append(row)
        return out
