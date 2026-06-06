from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timedelta
from typing import Any, Dict

@dataclass
class WebsocketRecoveryDecision:
    status: str
    action: str
    reconnect_attempts: int
    message: str
    allow_trading_scan: bool
    allow_dashboard: bool = True
    timestamp: str = ''
    def to_dict(self)->Dict[str,Any]:
        d=asdict(self); d['timestamp']=d['timestamp'] or datetime.now().isoformat(timespec='seconds'); return d

class WebsocketRecoveryManager:
    def __init__(self, max_silent_seconds:int=60, max_attempts:int=5) -> None:
        self.max_silent_seconds=max_silent_seconds; self.max_attempts=max_attempts; self.attempts=0; self.last_tick_at: datetime|None=None
    def on_tick(self, when:datetime|None=None)->None:
        self.last_tick_at=when or datetime.now(); self.attempts=0
    def evaluate(self)->WebsocketRecoveryDecision:
        now=datetime.now()
        if not self.last_tick_at:
            return WebsocketRecoveryDecision('NO_TICK_YET','WAIT_FOR_FIRST_TICK',self.attempts,'No websocket tick received yet.',False)
        silent=(now-self.last_tick_at).total_seconds()
        if silent <= self.max_silent_seconds:
            return WebsocketRecoveryDecision('OK','NONE',self.attempts,'Websocket feed is fresh.',True)
        self.attempts+=1
        if self.attempts<=self.max_attempts:
            return WebsocketRecoveryDecision('STALE','RECONNECT_WEBSOCKET',self.attempts,f'No tick for {silent:.0f}s. Reconnect websocket and pause entries.',False)
        return WebsocketRecoveryDecision('FAILED','API_FAILURE_LOCK',self.attempts,'Websocket did not recover after max attempts. Lock live entries.',False)
