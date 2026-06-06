from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List

def _f(x,d=0.0):
    try: return float(x)
    except Exception: return d

@dataclass
class LifecycleDecision:
    trade_id: str
    stage: str
    action: str
    reason: str
    partial_book_pct: float = 0.0
    trailing_sl: float = 0.0
    exit_reason_classification: str = ''
    warnings: List[str] = field(default_factory=list)
    timestamp: str = ''
    def to_dict(self):
        d=asdict(self); d['timestamp']=d['timestamp'] or datetime.now().isoformat(timespec='seconds'); return d

class TradeLifecycleIntelligence:
    """Manages pre-entry, entry confirmation, post-entry monitoring and exits."""
    def pre_entry_check(self, setup:Dict[str,Any])->LifecycleDecision:
        q=_f(setup.get('trade_quality_score') or setup.get('trade_intelligence_pre_score'))
        if q<=0: return LifecycleDecision(setup.get('trade_id','PENDING'),'PRE_ENTRY','WAIT','No quality score available yet.')
        if q< _f(setup.get('required_score'),75): return LifecycleDecision(setup.get('trade_id','PENDING'),'PRE_ENTRY','WAIT','Trade quality is below required threshold.')
        return LifecycleDecision(setup.get('trade_id','PENDING'),'PRE_ENTRY','ALLOW_CONFIRMATION','Setup quality is acceptable; wait for entry confirmation.')
    def entry_confirmation(self, setup:Dict[str,Any])->LifecycleDecision:
        confirmed=str(setup.get('entry_confirmed') or setup.get('candle_confirmation') or '').upper() in {'TRUE','YES','CONFIRMED','PASS'}
        if not confirmed: return LifecycleDecision(setup.get('trade_id','PENDING'),'ENTRY_CONFIRMATION','WAIT','Entry candle confirmation is missing.')
        return LifecycleDecision(setup.get('trade_id','PENDING'),'ENTRY_CONFIRMATION','APPROVE_ENTRY','Entry confirmation passed.')
    def post_entry_monitor(self, position:Dict[str,Any])->LifecycleDecision:
        tid=str(position.get('trade_id') or 'UNKNOWN'); pnl=_f(position.get('net_pnl') or position.get('unrealized_pnl')); risk=max(1,_f(position.get('max_loss') or position.get('risk_amount'),1)); rr=pnl/risk
        if rr>=1.5: return LifecycleDecision(tid,'POST_ENTRY','BOOK_PARTIAL_AND_TRAIL','Profit target reached; protect gains.',50,_f(position.get('entry_price')),'PROFIT_PROTECTION')
        if rr>=0.8: return LifecycleDecision(tid,'POST_ENTRY','TRAIL_STOP','Trade is profitable; move to protective trailing stop.',0,_f(position.get('entry_price')),'TRAILING_PROFIT')
        if str(position.get('reversal_warning','')).upper() in {'TRUE','YES','HIGH'}: return LifecycleDecision(tid,'POST_ENTRY','EXIT_OR_REDUCE','Reversal warning detected.','',0,'REVERSAL_WARNING')
        return LifecycleDecision(tid,'POST_ENTRY','HOLD','No exit trigger yet.')
    def classify_exit(self, position:Dict[str,Any], reason:str)->str:
        r=str(reason).upper()
        if 'TARGET' in r or 'PROFIT' in r: return 'PROFIT_TARGET_OR_PROTECTION'
        if 'SL' in r or 'STOP' in r: return 'STOP_LOSS'
        if 'REVERS' in r: return 'REVERSAL_EXIT'
        if 'TIME' in r or 'SQUARE' in r: return 'TIME_OR_SQUAREOFF_EXIT'
        if 'THETA' in r or 'DECAY' in r: return 'PREMIUM_DECAY_EXIT'
        return 'MANUAL_OR_OTHER_EXIT'
