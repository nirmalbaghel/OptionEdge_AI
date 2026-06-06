from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.contracts.models import SCHEMA_VERSION

@dataclass(frozen=True)
class BrokerDesyncEvent:
    schema_version: str
    timestamp: str
    status: str
    severity: str
    decision_id: str = "NO_DECISION"
    trade_id: str = "NO_TRADE"
    mismatches: List[str] = field(default_factory=list)
    broker_positions: List[Dict[str, Any]] = field(default_factory=list)
    broker_orders: List[Dict[str, Any]] = field(default_factory=list)

class LiveBrokerReconciliationManager:
    """Compares system position state with broker positions/orders."""
    def __init__(self, broker: Any, settings: Any):
        self.broker = broker
        self.settings = settings
    def reconcile_positions(self, managed_positions: List[Any]) -> BrokerDesyncEvent:
        broker_positions = self._safe_positions()
        broker_orders = self._safe_orders()
        mismatches: List[str] = []
        broker_symbols = {str(p.get('tradingsymbol') or p.get('symbol') or '') for p in broker_positions}
        for pos in managed_positions:
            for leg in getattr(pos, 'legs', []):
                if getattr(leg, 'tradingsymbol', None) and leg.tradingsymbol not in broker_symbols and str(getattr(pos, 'mode', '')).upper() == 'LIVE':
                    mismatches.append(f"BROKER_POSITION_MISSING:{leg.tradingsymbol}")
        status = "DESYNC" if mismatches else "SYNCED"
        return BrokerDesyncEvent(SCHEMA_VERSION, datetime.now().isoformat(), status, "FATAL" if mismatches else "INFO", mismatches=mismatches, broker_positions=broker_positions[:20], broker_orders=broker_orders[:20])
    def _safe_positions(self):
        try: return list(self.broker.positions() or [])
        except Exception: return []
    def _safe_orders(self):
        try: return list(self.broker.orders() or [])
        except Exception: return []
