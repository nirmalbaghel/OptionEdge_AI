from __future__ import annotations

import csv
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher


def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, '', 'None', 'null'):
            return default
        return float(v)
    except Exception:
        return default


def _dt(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime): return v
    if v is None: return None
    s=str(v).strip().replace('Z','+00:00')
    for fmt in (None, '%Y-%m-%d %H:%M:%S', '%Y-%m-%d %H:%M', '%d-%m-%Y %H:%M:%S'):
        try: return datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
        except Exception: pass
    return None

@dataclass(frozen=True)
class OptionReplayCosts:
    brokerage_per_order: float = 20.0
    slippage_bps: float = 8.0
    exchange_and_tax_bps: float = 3.5

@dataclass(frozen=True)
class OptionReplayTrade:
    trade_id: str
    instrument: str
    strategy: str
    entry_time: str
    exit_time: str
    legs: List[Dict[str, Any]]
    gross_pnl: float
    costs: float
    net_pnl: float
    exit_reason: str
    data_quality: str

    def to_dict(self) -> Dict[str, Any]: return dict(self.__dict__)

class RealOptionPremiumReplayEngine:
    """Exact option-premium replay when historical option candles are available.

    Supported inputs:
    1. data/historical/options/{INSTRUMENT}_{DATE}_option_premiums.csv
       columns: timestamp,tradingsymbol,strike,option_type,open,high,low,close,bid,ask,oi,iv,delta,gamma,theta,vega
    2. data/historical/options/{INSTRUMENT}_{DATE}_{STRIKE}_{CE|PE}_1m.csv
       columns: timestamp/date,open,high,low,close,bid,ask,oi,iv,delta,gamma,theta,vega
    """
    def __init__(self, historical_dir: str = 'data/historical', output_dir: str = 'data/reports/backtesting', historical_fetcher: KiteHistoricalDataFetcher | None = None) -> None:
        self.historical_dir=Path(historical_dir); self.option_dir=self.historical_dir/'options'; self.output_dir=Path(output_dir); self.historical_fetcher=historical_fetcher

    def load_premium_book(self, instrument: str, date: str) -> Tuple[Dict[str, List[Dict[str, Any]]], str, List[str]]:
        instrument=instrument.upper(); warnings=[]; book: Dict[str,List[Dict[str,Any]]]={}
        wide=self.option_dir/f'{instrument}_{date}_option_premiums.csv'
        if wide.exists():
            for r in self._read_csv(wide, date):
                key=str(r.get('tradingsymbol') or f"{instrument}_{r.get('strike')}_{r.get('option_type')}").upper()
                book.setdefault(key,[]).append(r)
            for rows in book.values(): rows.sort(key=lambda x:x['timestamp'])
            return book, str(wide), warnings
        for path in sorted(self.option_dir.glob(f'{instrument}_{date}_*_1m.csv')):
            parts=path.stem.split('_')
            key='_'.join(parts[:-1]).upper()
            rows=self._read_csv(path,date)
            if rows: book[key]=rows
        if not book and self.historical_fetcher is not None:
            fetch = self.historical_fetcher.fetch_option_premiums(instrument, date)
            if fetch.status == 'OK' and fetch.file_path:
                for r in self._read_csv(Path(fetch.file_path), date):
                    key=str(r.get('tradingsymbol') or f"{instrument}_{r.get('strike')}_{r.get('option_type')}").upper()
                    book.setdefault(key,[]).append(r)
                for rows in book.values(): rows.sort(key=lambda x:x['timestamp'])
                return book, fetch.file_path, fetch.warnings
            warnings.extend(fetch.warnings)
            warnings.append('Runtime Kite option-premium fetch failed: '+(fetch.error or fetch.status))
            return {}, 'KITE_RUNTIME_FETCH:'+fetch.status, warnings
        if not book:
            warnings.append('No historical option-premium candles available from local cache or runtime Kite fetch. Real option replay cannot run; index-proxy backtest remains available.')
            return {}, 'NOT_FOUND', warnings
        return book, str(self.option_dir), warnings

    def replay_trades(self, *, instrument: str, date: str, planned_trades: Iterable[Dict[str, Any]], costs: OptionReplayCosts | None = None) -> Dict[str, Any]:
        costs=costs or OptionReplayCosts(); book, source, warnings = self.load_premium_book(instrument, date)
        if not book:
            return {'status':'NO_OPTION_PREMIUM_DATA','instrument':instrument,'date':date,'data_source':source,'warnings':warnings,'trades':[],'summary':{'net_pnl':0,'trades':0}}
        out=[]
        for i,t in enumerate(planned_trades or []):
            out.append(self._replay_one(i,t,book,costs,instrument))
        wins=[x['net_pnl'] for x in out if x['net_pnl']>0]; losses=[x['net_pnl'] for x in out if x['net_pnl']<0]
        payload={'status':'OK','mode':'REAL_OPTION_PREMIUM_REPLAY','instrument':instrument,'date':date,'data_source':source,'warnings':warnings,'trades':out,'summary':{'trades':len(out),'net_pnl':round(sum(x['net_pnl'] for x in out),2),'gross_pnl':round(sum(x['gross_pnl'] for x in out),2),'costs':round(sum(x['costs'] for x in out),2),'profit_factor':round(sum(wins)/abs(sum(losses)),2) if losses else (999.0 if wins else 0.0)}}
        self._persist(payload); return payload

    def _replay_one(self, idx:int, t:Dict[str,Any], book:Dict[str,List[Dict[str,Any]]], costs:OptionReplayCosts, instrument:str)->Dict[str,Any]:
        entry=_dt(t.get('entry_time')); exit=_dt(t.get('exit_time'))
        legs=list(t.get('legs') or [])
        if not legs and t.get('tradingsymbol'):
            legs=[{'tradingsymbol':t.get('tradingsymbol'),'transaction':t.get('side','BUY'),'qty':t.get('quantity',1)}]
        leg_rows=[]; gross=0.0; turnover=0.0; dq=[]
        for leg in legs:
            key=str(leg.get('tradingsymbol') or leg.get('symbol') or '').upper()
            if key not in book:
                # fallback by strike/option type contains
                strike=str(leg.get('strike','')).replace('.0',''); opt=str(leg.get('option_type','')).upper()
                candidates=[k for k in book if strike and strike in k and (not opt or opt in k)]
                key=candidates[0] if candidates else key
            rows=book.get(key,[])
            er=self._nearest(rows, entry); xr=self._nearest(rows, exit)
            if not er or not xr:
                dq.append(f'missing candles for {key}'); continue
            side=str(leg.get('transaction') or leg.get('side') or 'BUY').upper()
            qty=abs(int(_f(leg.get('qty') or leg.get('quantity') or 1,1)))
            entry_px=self._tradable_price(er, side, True, costs.slippage_bps)
            exit_px=self._tradable_price(xr, side, False, costs.slippage_bps)
            pnl=(exit_px-entry_px)*qty if side=='BUY' else (entry_px-exit_px)*qty
            gross += pnl; turnover += (entry_px+exit_px)*qty
            leg_rows.append({'tradingsymbol':key,'side':side,'qty':qty,'entry_price':round(entry_px,2),'exit_price':round(exit_px,2),'leg_pnl':round(pnl,2),'entry_oi':er.get('oi'),'exit_oi':xr.get('oi'),'entry_iv':er.get('iv'),'exit_iv':xr.get('iv'),'delta':er.get('delta'),'theta':er.get('theta')})
        cst= len(leg_rows)*2*costs.brokerage_per_order + turnover*costs.exchange_and_tax_bps/10000.0
        return OptionReplayTrade(t.get('trade_id') or f'OPT-BT-{instrument}-{idx+1}', instrument, t.get('strategy','UNKNOWN'), str(t.get('entry_time','')), str(t.get('exit_time','')), leg_rows, round(gross,2), round(cst,2), round(gross-cst,2), t.get('exit_reason','REPLAY_EXIT'), 'OK' if not dq else '; '.join(dq)).to_dict()

    def _tradable_price(self, row:Dict[str,Any], side:str, is_entry:bool, slippage_bps:float)->float:
        close=_f(row.get('close'))
        bid=_f(row.get('bid'), close); ask=_f(row.get('ask'), close)
        if side=='BUY': px=ask if is_entry else bid
        else: px=bid if is_entry else ask
        slip=px*slippage_bps/10000.0
        return max(0.05, px+slip if (side=='BUY')==is_entry else px-slip)

    def _nearest(self, rows:List[Dict[str,Any]], ts:Optional[datetime])->Optional[Dict[str,Any]]:
        if not rows or ts is None: return None
        return min(rows, key=lambda r: abs((_dt(r.get('timestamp'))-ts).total_seconds()) if _dt(r.get('timestamp')) else 10**9)

    def _read_csv(self,path:Path,date_filter:str)->List[Dict[str,Any]]:
        out=[]
        with path.open('r',encoding='utf-8-sig',newline='') as fh:
            for r in csv.DictReader(fh):
                ts=_dt(r.get('timestamp') or r.get('date') or r.get('datetime') or r.get('time'))
                if not ts or ts.date().isoformat()!=date_filter: continue
                row={k.lower():v for k,v in r.items()}
                row['timestamp']=ts
                for k in ['open','high','low','close','bid','ask','oi','iv','delta','gamma','theta','vega','strike']:
                    if k in row: row[k]=_f(row[k])
                out.append(row)
        return out

    def _persist(self,payload:Dict[str,Any])->None:
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            (self.output_dir/f"real_option_replay_{payload.get('instrument')}_{payload.get('date')}.json").write_text(json.dumps(payload,indent=2,default=str),encoding='utf-8')
        except Exception: pass
