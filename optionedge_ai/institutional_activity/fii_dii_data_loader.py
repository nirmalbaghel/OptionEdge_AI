from __future__ import annotations
from dataclasses import dataclass, field
from pathlib import Path
from datetime import datetime
from typing import Any, Dict, List
import csv, json

@dataclass
class FiiDiiRecord:
    date: str
    fii_cash: float = 0.0
    dii_cash: float = 0.0
    fii_index_futures_net: float = 0.0
    fii_index_options_net: float = 0.0
    client_index_options_net: float = 0.0
    proprietary_index_options_net: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

class FiiDiiDataLoader:
    """Loads NSE/participant/FII-DII style data from configurable CSV/JSON files.

    The loader is deliberately deterministic and offline-friendly. Users can later
    wire official data vendors/APIs without changing downstream analyzers.
    """
    def __init__(self, cash_path: str | None = None, derivatives_path: str | None = None):
        self.cash_path = cash_path
        self.derivatives_path = derivatives_path

    def load_latest(self) -> FiiDiiRecord:
        cash = self._latest_row(self.cash_path)
        deriv = self._latest_row(self.derivatives_path)
        date = cash.get('date') or cash.get('Date') or deriv.get('date') or deriv.get('Date') or datetime.now().date().isoformat()
        return FiiDiiRecord(
            date=str(date),
            fii_cash=self._num(cash, 'fii_cash', 'FII', 'FII Cash', 'fii_net'),
            dii_cash=self._num(cash, 'dii_cash', 'DII', 'DII Cash', 'dii_net'),
            fii_index_futures_net=self._num(deriv, 'fii_index_futures_net', 'FII Index Futures', 'fii_fut_net'),
            fii_index_options_net=self._num(deriv, 'fii_index_options_net', 'FII Index Options', 'fii_opt_net'),
            client_index_options_net=self._num(deriv, 'client_index_options_net', 'Client Index Options', 'client_opt_net'),
            proprietary_index_options_net=self._num(deriv, 'proprietary_index_options_net', 'Pro Index Options', 'pro_opt_net'),
            metadata={'cash_row': cash, 'derivatives_row': deriv},
        )

    def _latest_row(self, path: str | None) -> Dict[str, Any]:
        if not path:
            return {}
        p = Path(path)
        if not p.exists():
            return {}
        if p.suffix.lower() == '.json':
            data = json.loads(p.read_text(encoding='utf-8'))
            if isinstance(data, list):
                return data[-1] if data else {}
            if isinstance(data, dict):
                rows = data.get('rows') or data.get('data')
                if isinstance(rows, list):
                    return rows[-1] if rows else {}
                return data
        rows: List[Dict[str, Any]] = []
        with p.open('r', encoding='utf-8-sig', newline='') as f:
            for row in csv.DictReader(f):
                rows.append(row)
        return rows[-1] if rows else {}

    def _num(self, row: Dict[str, Any], *keys: str) -> float:
        for k in keys:
            if k in row and row[k] not in (None, ''):
                try:
                    return float(str(row[k]).replace(',', '').strip())
                except ValueError:
                    return 0.0
        return 0.0
