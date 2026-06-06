from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List
import csv, json

@dataclass
class ExternalMarketSignal:
    name: str
    value: float = 0.0
    previous: float = 0.0
    change_pct: float = 0.0
    score: float = 50.0
    bias: str = 'NEUTRAL'
    metadata: Dict[str, Any] = field(default_factory=dict)

class FileBackedSignalLoader:
    """Loads latest external market value from CSV/JSON/manual config.

    Expected CSV columns: name,value,previous,change_pct or simply latest rows
    with instrument-specific names. This keeps the module vendor-neutral.
    """
    def latest(self, path: str | None, name: str, fallback_value: float = 0.0) -> ExternalMarketSignal:
        row = self._row(path, name)
        value = self._num(row.get('value', fallback_value))
        previous = self._num(row.get('previous', row.get('prev', value)))
        change_pct = self._num(row.get('change_pct', row.get('change', 0.0)))
        if change_pct == 0 and previous:
            change_pct = ((value - previous) / previous) * 100
        return self._signal(name, value, previous, change_pct, row)

    def _signal(self, name: str, value: float, previous: float, change_pct: float, row: Dict[str, Any]) -> ExternalMarketSignal:
        score = max(0.0, min(100.0, 50 + change_pct * 7.5))
        bias = 'BULLISH' if score >= 57 else 'BEARISH' if score <= 43 else 'NEUTRAL'
        return ExternalMarketSignal(name, value, previous, round(change_pct, 4), round(score, 2), bias, {'row': row})

    def _row(self, path: str | None, name: str) -> Dict[str, Any]:
        if not path:
            return {}
        p = Path(path)
        if not p.exists():
            return {}
        if p.suffix.lower() == '.json':
            data = json.loads(p.read_text(encoding='utf-8'))
            rows = data if isinstance(data, list) else data.get('data', [data]) if isinstance(data, dict) else []
            for row in reversed(rows):
                if str(row.get('name', row.get('symbol', name))).upper() == name.upper():
                    return dict(row)
            return rows[-1] if rows else {}
        rows: List[Dict[str, Any]] = []
        with p.open('r', encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                rows.append(row)
        for row in reversed(rows):
            if str(row.get('name', row.get('symbol', name))).upper() == name.upper():
                return row
        return rows[-1] if rows else {}

    def _num(self, value: Any) -> float:
        try:
            return float(str(value).replace(',', '').replace('%', '').strip())
        except Exception:
            return 0.0
