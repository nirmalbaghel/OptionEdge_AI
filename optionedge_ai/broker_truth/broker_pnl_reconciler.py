from __future__ import annotations
from typing import Any, Dict

def _f(v: Any, default: float=0.0)->float:
    try:
        return float(v)
    except Exception:
        return default

class BrokerPnlReconciler:
    def compare(self, internal: Dict[str, Any], broker: Dict[str, Any], tolerance: float) -> Dict[str, Any]:
        internal_pnl = _f(internal.get("pnl"))
        broker_pnl = _f(broker.get("pnl"))
        diff = round(internal_pnl - broker_pnl, 2)
        return {"approved": abs(diff) <= float(tolerance), "internal_pnl": internal_pnl, "broker_pnl": broker_pnl, "pnl_diff": diff, "tolerance": tolerance}
