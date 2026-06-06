from __future__ import annotations
from typing import Any, Dict, Iterable, List

class PatternAnnotationEngine:
    def normalize(self, events: Iterable[Dict[str, Any]] | None) -> List[Dict[str, Any]]:
        out = []
        for e in events or []:
            if not isinstance(e, dict):
                continue
            out.append({
                "label": str(e.get("pattern") or e.get("event_type") or e.get("name") or "Pattern")[:32],
                "direction": str(e.get("direction") or e.get("final_direction") or "").upper(),
                "price": e.get("price") or e.get("level") or e.get("close"),
                "time": e.get("timestamp") or e.get("time") or e.get("date"),
            })
        return out[-5:]
