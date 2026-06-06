from __future__ import annotations
from typing import Iterable, Dict, Any
from optionedge_ai.common.numerics import safe_float, max_drawdown

class DailyDrawdownGuard:
    def evaluate(self, realized_pnl: Iterable[float], capital: float, max_daily_loss_pct: float = 1.0) -> Dict[str, Any]:
        vals=[safe_float(v) for v in realized_pnl]; total=sum(vals); limit=-abs(safe_float(capital)*safe_float(max_daily_loss_pct)/100.0); equity=[]; x=0.0
        for v in vals: x+=v; equity.append(x)
        dd=max_drawdown(equity)
        blocked= total<=limit or dd<=limit
        return {"blocked":blocked,"daily_pnl":round(total,2),"max_drawdown":round(dd,2),"loss_limit":round(limit,2),"reason":"DAILY_DRAWDOWN_LIMIT" if blocked else "OK"}
