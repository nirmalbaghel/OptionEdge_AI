from __future__ import annotations
import csv, json, hashlib
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Sequence

TIMEFRAMES = ("1m", "3m", "5m", "15m", "30m")

def _row(obj: Any) -> Dict[str, Any]:
    if hasattr(obj, 'to_dict'): return obj.to_dict()
    if hasattr(obj, '__dict__'): return {k:v for k,v in obj.__dict__.items() if not k.startswith('_')}
    return dict(obj or {})

def _ts(v: Any) -> str:
    if isinstance(v, datetime): return v.isoformat(timespec='seconds')
    return str(v or datetime.now().isoformat(timespec='seconds'))

class ReliableMarketDataRecorder:
    """Replay-grade market data writer.

    Saves normalized candle, option premium, chain and OI/IV/Greeks snapshots so
    a future replay uses the exact data the live system saw. It is append-only,
    idempotent per file row hash, and safe to call repeatedly from scanner loops.
    """
    def __init__(self, base_dir: str = 'data/historical', log_dir: str = 'data/logs/data_reliability') -> None:
        self.base=Path(base_dir); self.log_dir=Path(log_dir); self._seen: Dict[str,set[str]]={}

    def save_candles(self, instrument: str, timeframe: str, candles: Iterable[Dict[str,Any]], date: str | None = None) -> Path:
        tf = timeframe.lower().replace(' ', '')
        if tf not in TIMEFRAMES: tf = timeframe
        rows=[]
        for c in candles or []:
            r=_row(c); ts=_ts(r.get('timestamp') or r.get('date') or r.get('datetime') or r.get('time'))
            rows.append({'timestamp':ts,'date':ts,'instrument':instrument.upper(),'timeframe':tf,'open':r.get('open'),'high':r.get('high'),'low':r.get('low'),'close':r.get('close'),'volume':r.get('volume',0),'source':r.get('source','LIVE'),'quality':r.get('quality','OK')})
        d=date or (rows[0]['timestamp'][:10] if rows else datetime.now().date().isoformat())
        p=self.base/d/instrument.upper()/f'{instrument.upper()}_{d}_{tf}.csv'
        self._append_csv(p, rows, ['timestamp','date','instrument','timeframe','open','high','low','close','volume','source','quality'])
        return p

    def save_option_premiums(self, instrument: str, rows: Iterable[Dict[str,Any]], date: str | None = None) -> Path:
        out=[]
        for x in rows or []:
            r=_row(x); ts=_ts(r.get('timestamp') or r.get('date') or r.get('datetime') or r.get('time'))
            out.append({'timestamp':ts,'instrument':instrument.upper(),'tradingsymbol':r.get('tradingsymbol') or r.get('symbol'),'strike':r.get('strike'),'option_type':r.get('option_type') or r.get('type'),'open':r.get('open'),'high':r.get('high'),'low':r.get('low'),'close':r.get('close'),'bid':r.get('bid'),'ask':r.get('ask'),'oi':r.get('oi'),'iv':r.get('iv'),'delta':r.get('delta'),'gamma':r.get('gamma'),'theta':r.get('theta'),'vega':r.get('vega'),'quality':r.get('quality','OK')})
        d=date or (out[0]['timestamp'][:10] if out else datetime.now().date().isoformat())
        p=self.base/d/instrument.upper()/f'{instrument.upper()}_{d}_option_premiums.csv'
        self._append_csv(p,out,['timestamp','instrument','tradingsymbol','strike','option_type','open','high','low','close','bid','ask','oi','iv','delta','gamma','theta','vega','quality'])
        # also mirror to legacy path used by real_option_premium_replay_engine
        legacy=self.base/'options'/f'{instrument.upper()}_{d}_option_premiums.csv'
        self._append_csv(legacy,out,['timestamp','instrument','tradingsymbol','strike','option_type','open','high','low','close','bid','ask','oi','iv','delta','gamma','theta','vega','quality'])
        return p

    def save_option_chain_snapshot(self, instrument: str, snapshot: Any, when: datetime | None = None) -> Path:
        when=when or datetime.now(); d=when.date().isoformat()
        p=self.base/d/instrument.upper()/f'{instrument.upper()}_{d}_option_chain.jsonl'
        self._append_jsonl(p,[{'timestamp':when.isoformat(timespec='seconds'),'instrument':instrument.upper(),'snapshot':self._serial(snapshot)}])
        return p

    def save_oi_iv_greeks_snapshot(self, instrument: str, snapshot: Any, when: datetime | None = None) -> Path:
        when=when or datetime.now(); d=when.date().isoformat()
        p=self.base/d/instrument.upper()/f'{instrument.upper()}_{d}_oi_iv_greeks.jsonl'
        self._append_jsonl(p,[{'timestamp':when.isoformat(timespec='seconds'),'instrument':instrument.upper(),'snapshot':self._serial(snapshot)}])
        return p

    def _append_csv(self,p:Path,rows:List[Dict[str,Any]],fields:Sequence[str])->None:
        p.parent.mkdir(parents=True, exist_ok=True); exists=p.exists(); seen=self._seen.setdefault(str(p),set())
        if exists and not seen:
            try:
                for line in p.read_text(encoding='utf-8',errors='ignore').splitlines()[1:]: seen.add(hashlib.sha1(line.encode()).hexdigest())
            except Exception: pass
        with p.open('a',encoding='utf-8',newline='') as fh:
            wr=csv.DictWriter(fh,fieldnames=list(fields),extrasaction='ignore')
            if not exists: wr.writeheader()
            for r in rows:
                line='|'.join(str(r.get(k,'')) for k in fields); h=hashlib.sha1(line.encode()).hexdigest()
                if h in seen: continue
                seen.add(h); wr.writerow({k:r.get(k) for k in fields})

    def _append_jsonl(self,p:Path,rows:Iterable[Any])->None:
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open('a',encoding='utf-8') as fh:
            for r in rows: fh.write(json.dumps(self._serial(r),ensure_ascii=False,default=str)+'\n')
    def _serial(self,x:Any)->Any:
        if hasattr(x,'to_dict'): return x.to_dict()
        if hasattr(x,'__dict__'): return {k:self._serial(v) for k,v in x.__dict__.items() if not k.startswith('_')}
        if isinstance(x,dict): return {k:self._serial(v) for k,v in x.items()}
        if isinstance(x,(list,tuple)): return [self._serial(v) for v in x]
        return x
