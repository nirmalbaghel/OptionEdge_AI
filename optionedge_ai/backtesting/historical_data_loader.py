from __future__ import annotations
import csv
from pathlib import Path
from typing import Dict, List
class HistoricalDataLoader:
    def load_csv(self, path: str) -> List[Dict[str,str]]:
        with Path(path).open('r',encoding='utf-8',newline='') as fh: return list(csv.DictReader(fh))
