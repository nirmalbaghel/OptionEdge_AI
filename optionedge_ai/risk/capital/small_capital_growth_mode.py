from __future__ import annotations
from dataclasses import dataclass, asdict, field
from typing import Any, Dict, List

def _f(x,d=0.0):
    try: return float(x)
    except Exception: return d

@dataclass
class SmallCapitalGrowthDecision:
    approved: bool
    capital_mode: str
    action: str
    quantity: int
    max_risk_allowed: float
    reasons: List[str] = field(default_factory=list)
    preferred_strategy: str = ''
    def to_dict(self): return asdict(self)

class SmallCapitalGrowthMode:
    """Personal small-capital rules: survive first, grow second."""
    BLOCKED_FAMILIES={'VOLATILITY_SELLING','UNDEFINED_RISK','NAKED_SELLING','COMPLEX','DYNAMIC_HEDGE','ARBITRAGE'}
    def __init__(self, small_capital_threshold:float=75000, risk_pct:float=1.0, max_trades_per_day:int=2) -> None:
        self.small_capital_threshold=small_capital_threshold; self.risk_pct=risk_pct; self.max_trades_per_day=max_trades_per_day
    def decide(self, *, capital:float, strategy:str, risk_type:str='', family:str='', premium:float=0, momentum_score:float=0, liquidity_score:float=100, estimated_max_loss:float=0, trades_today:int=0, revenge_reentry:bool=False, averaging:bool=False, naked_selling:bool=False)->SmallCapitalGrowthDecision:
        cap=_f(capital); small=cap<=self.small_capital_threshold; max_risk=round(cap*self.risk_pct/100,2) if cap else 0; reasons=[]
        if small:
            if naked_selling: reasons.append('Naked selling is blocked in small-capital mode.')
            if averaging: reasons.append('Averaging is blocked in small-capital mode.')
            if revenge_reentry: reasons.append('Revenge re-entry is blocked in small-capital mode.')
            if trades_today>=self.max_trades_per_day: reasons.append('Max high-quality trades for today reached.')
            if any(x in str(risk_type).upper() for x in ('UNDEFINED','NAKED')) or str(family).upper() in self.BLOCKED_FAMILIES: reasons.append('Strategy is not small-capital friendly.')
            if liquidity_score<65: reasons.append('Option liquidity is too weak for small capital.')
            if premium>max_risk*0.8 and momentum_score<75: reasons.append('Premium is expensive without strong momentum.')
            if estimated_max_loss>max_risk and max_risk>0: reasons.append('One loss can damage capital beyond allowed risk.')
        qty=0 if reasons else max(1,int(max_risk/max(1,estimated_max_loss or premium or 1)))
        pref='bull_call_spread / bear_put_spread / defined-risk credit spread only' if small else 'context-based strategy playbook'
        return SmallCapitalGrowthDecision(not reasons,'SMALL_CAPITAL' if small else 'NORMAL_CAPITAL','APPROVE_DEFINED_RISK' if not reasons else 'NO_TRADE',qty,max_risk,reasons,pref)
