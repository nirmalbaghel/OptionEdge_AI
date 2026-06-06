from __future__ import annotations

import csv
import json
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List

@dataclass
class DataCollectionManifest:
    date: str
    instrument: str
    files: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    status: str = 'CREATED'
    def to_dict(self)->Dict[str,Any]: return dict(self.__dict__)

class HistoricalMarketDataCollector:
    """Local market-data recorder for future exact replay.

    It writes normalized CSV/JSONL snapshots that can later feed date-wise replay:
    spot candles, option candles, option-chain snapshots, OI/IV/Greeks, decisions,
    rejected setups, and paper/live executions. It is intentionally broker-agnostic;
    callers can pass data from Kite or from existing OptionEdge_AI runtime objects.
    """
    def __init__(self, base_dir: str = 'data/historical') -> None:
        self.base=Path(base_dir)

    def collect_runtime_snapshot(self, *, instrument: str, when: datetime | None = None, spot_candles: Iterable[Dict[str,Any]] | None = None, option_candles: Iterable[Dict[str,Any]] | None = None, option_chain: Any = None, decision: Any = None, rejected_setups: Iterable[Dict[str,Any]] | None = None, executions: Iterable[Dict[str,Any]] | None = None) -> DataCollectionManifest:
        when=when or datetime.now(); d=when.date().isoformat(); inst=instrument.upper(); manifest=DataCollectionManifest(date=d,instrument=inst)
        day_dir=self.base/d/inst; day_dir.mkdir(parents=True, exist_ok=True)
        if spot_candles:
            path=day_dir/f'{inst}_{d}_1m.csv'; self._append_csv(path, spot_candles, ['date','open','high','low','close','volume']); manifest.files.append(str(path))
        if option_candles:
            path=day_dir/f'{inst}_{d}_option_premiums.csv'; self._append_csv(path, option_candles, ['timestamp','tradingsymbol','strike','option_type','open','high','low','close','bid','ask','oi','iv','delta','gamma','theta','vega']); manifest.files.append(str(path))
        if option_chain is not None:
            path=day_dir/f'{inst}_{d}_option_chain.jsonl'; self._append_jsonl(path, [self._serialize(option_chain)]); manifest.files.append(str(path))
        if decision is not None:
            path=day_dir/f'{inst}_{d}_decisions.jsonl'; self._append_jsonl(path, [self._serialize(decision)]); manifest.files.append(str(path))
        if rejected_setups:
            path=day_dir/f'{inst}_{d}_rejected_setups.jsonl'; self._append_jsonl(path, rejected_setups); manifest.files.append(str(path))
        if executions:
            path=day_dir/f'{inst}_{d}_executions.jsonl'; self._append_jsonl(path, executions); manifest.files.append(str(path))
        if not manifest.files:
            manifest.status='NO_DATA_SUPPLIED'; manifest.warnings.append('No runtime data was supplied to collector.')
        return manifest

    def _append_csv(self,path:Path,rows:Iterable[Dict[str,Any]],fields:List[str])->None:
        exists=path.exists(); path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a',encoding='utf-8',newline='') as fh:
            wr=csv.DictWriter(fh,fieldnames=fields,extrasaction='ignore')
            if not exists: wr.writeheader()
            for r in rows: wr.writerow({k: r.get(k) for k in fields})
    def _append_jsonl(self,path:Path,rows:Iterable[Any])->None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('a',encoding='utf-8') as fh:
            for r in rows: fh.write(json.dumps(self._serialize(r),default=str,ensure_ascii=False)+'\n')
    def _serialize(self,obj:Any)->Any:
        if hasattr(obj,'to_dict'):
            return obj.to_dict()
        if hasattr(obj,'__dict__'):
            return {k:self._serialize(v) for k,v in obj.__dict__.items() if not k.startswith('_')}
        if isinstance(obj,dict): return {k:self._serialize(v) for k,v in obj.items()}
        if isinstance(obj,(list,tuple)): return [self._serialize(x) for x in obj]
        return obj
