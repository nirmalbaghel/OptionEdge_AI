from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any, Dict, Iterable, List

@dataclass
class BrokerDesyncReport:
    status: str
    severity: str
    mismatches: List[Dict[str,Any]]
    action: str
    timestamp: str = ''
    def to_dict(self):
        d=asdict(self); d['timestamp']=d['timestamp'] or datetime.now().isoformat(timespec='seconds'); return d

class BrokerDesyncDetector:
    """Compares internal positions/orders with broker state before live actions."""
    def compare_positions(self, internal: Iterable[Dict[str,Any]], broker: Iterable[Dict[str,Any]]) -> BrokerDesyncReport:
        def key(x): return str(x.get('tradingsymbol') or x.get('symbol') or x.get('instrument') or '').upper()
        a={key(x):x for x in internal or [] if key(x)}; b={key(x):x for x in broker or [] if key(x)}; mism=[]
        for k in sorted(set(a)|set(b)):
            iq=float(a.get(k,{}).get('qty') or a.get(k,{}).get('quantity') or 0); bq=float(b.get(k,{}).get('qty') or b.get(k,{}).get('quantity') or 0)
            if iq!=bq: mism.append({'symbol':k,'internal_qty':iq,'broker_qty':bq,'reason':'QTY_MISMATCH'})
        if mism:
            return BrokerDesyncReport('DESYNC','ERROR',mism,'BLOCK_NEW_LIVE_TRADES_AND_RECONCILE')
        return BrokerDesyncReport('SYNCED','INFO',[],'ALLOW')
