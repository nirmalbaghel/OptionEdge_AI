from __future__ import annotations
from dataclasses import dataclass, field, asdict
from datetime import datetime, time
from typing import Any, Dict, Iterable, List

@dataclass
class ExecutionHardeningDecision:
    approved: bool
    status: str
    action: str
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str,Any] = field(default_factory=dict)
    timestamp: str = ''
    def to_dict(self):
        d=asdict(self); d['timestamp']=d['timestamp'] or datetime.now().isoformat(timespec='seconds'); return d

class LiveExecutionHardeningGuard:
    """Final live guard for fills, broker timeouts, API locks and reconciliation."""
    def __init__(self, max_daily_loss:float=1500, max_consecutive_losses:int=2, auto_squareoff_time:str='15:20') -> None:
        self.max_daily_loss=max_daily_loss; self.max_consecutive_losses=max_consecutive_losses; self.auto_squareoff_time=auto_squareoff_time
    def pre_order_check(self, *, mode:str, daily_pnl:float=0, consecutive_losses:int=0, broker_connected:bool=True, api_failure_lock:bool=False, emergency_kill:bool=False, open_positions:int=0, max_open_positions:int=1, broker_desync_status:str='SYNCED') -> ExecutionHardeningDecision:
        reasons=[]
        if emergency_kill: reasons.append('Emergency kill switch is active.')
        if api_failure_lock: reasons.append('API failure lock is active.')
        if not broker_connected and str(mode).upper()=='LIVE': reasons.append('Broker is not connected for LIVE order.')
        if daily_pnl <= -abs(self.max_daily_loss): reasons.append('Daily loss lock reached.')
        if consecutive_losses >= self.max_consecutive_losses: reasons.append('Consecutive loss lock reached.')
        if open_positions >= max_open_positions: reasons.append('Max open position limit reached.')
        if str(broker_desync_status).upper() not in {'SYNCED','OK',''}: reasons.append('Broker/internal position desync detected.')
        if self._after_squareoff_time(): reasons.append('Auto square-off window reached; new entries blocked.')
        return ExecutionHardeningDecision(not reasons,'APPROVED' if not reasons else 'BLOCKED','ALLOW_ORDER' if not reasons else 'BLOCK_ORDER',reasons,{'mode':mode,'daily_pnl':daily_pnl,'consecutive_losses':consecutive_losses,'open_positions':open_positions})
    def order_status_decision(self, status:str, filled_qty:int=0, requested_qty:int=0, error:str='')->ExecutionHardeningDecision:
        s=str(status).upper()
        if s in {'COMPLETE','FILLED'} and filled_qty>=requested_qty:
            return ExecutionHardeningDecision(True,'FILLED','MONITOR_POSITION',[],{'filled_qty':filled_qty})
        if s in {'COMPLETE','FILLED'} and 0<filled_qty<requested_qty:
            return ExecutionHardeningDecision(True,'PARTIAL_FILL','MONITOR_AND_CANCEL_REMAINING_OR_REPRICE',['Partial fill detected.'],{'filled_qty':filled_qty,'requested_qty':requested_qty})
        if s in {'REJECTED','CANCELLED','FAILED'}:
            return ExecutionHardeningDecision(False,s,'DO_NOT_RETRY_BLINDLY',[error or 'Broker rejected/cancelled order.'],{})
        return ExecutionHardeningDecision(False,'PENDING_OR_TIMEOUT','VERIFY_WITH_BROKER_BEFORE_ANY_NEW_ORDER',['Order not filled yet.'],{'status':status})
    def _after_squareoff_time(self)->bool:
        try:
            hh,mm=map(int,self.auto_squareoff_time.split(':')[:2]); return datetime.now().time()>=time(hh,mm)
        except Exception: return False
