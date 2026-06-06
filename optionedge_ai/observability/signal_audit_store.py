from __future__ import annotations
import csv, json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict
class SignalAuditStore:
    def __init__(self, base_path: str = "data/logs/signal_audit"):
        self.base=Path(base_path)
    def append(self, record: Dict[str, Any]) -> str:
        self.base.mkdir(parents=True,exist_ok=True); path=self.base/f"signal_audit_{datetime.now().date().isoformat()}.csv"; exists=path.exists(); row={k:(json.dumps(v,default=str) if isinstance(v,(dict,list)) else v) for k,v in {"timestamp":datetime.now().isoformat(), **(record or {})}.items()};
        with path.open('a',encoding='utf-8',newline='') as fh:
            writer=csv.DictWriter(fh, fieldnames=list(row.keys()), extrasaction='ignore')
            if not exists: writer.writeheader()
            writer.writerow(row)
        return str(path)
