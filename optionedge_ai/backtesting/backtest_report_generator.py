from __future__ import annotations
import json
from pathlib import Path
from typing import Any, Dict
class BacktestReportGenerator:
    def write_json(self, report: Dict[str, Any], path: str) -> str:
        p=Path(path); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(report,indent=2,default=str),encoding='utf-8'); return str(p)
