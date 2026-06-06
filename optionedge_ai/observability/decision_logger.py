from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict
class DecisionLogger:
    def __init__(self, base_path: str = "data/logs/decision_fusion"):
        self.base=Path(base_path)
    def log(self, record: Dict[str, Any]) -> str:
        self.base.mkdir(parents=True,exist_ok=True); path=self.base/f"decision_fusion_{datetime.now().date().isoformat()}.jsonl"; record={"logged_at":datetime.now().isoformat(), **(record or {})}; path.open('a',encoding='utf-8').write(json.dumps(record,default=str)+"\n"); return str(path)
