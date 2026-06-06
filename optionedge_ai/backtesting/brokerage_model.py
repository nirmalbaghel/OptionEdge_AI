from __future__ import annotations
from optionedge_ai.common.numerics import safe_float
class BrokerageModel:
    def estimate_options_intraday(self, turnover: float, orders: int = 2) -> float:
        turnover=safe_float(turnover); brokerage=min(20.0, turnover*0.0003)*max(1,orders); exch=turnover*0.00053; gst=(brokerage+exch)*0.18; stt=turnover*0.000625; stamp=turnover*0.00003
        return round(brokerage+exch+gst+stt+stamp,2)
