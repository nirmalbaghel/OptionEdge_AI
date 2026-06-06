from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, Iterable, List

def _f(x,d=0.0):
    try: return float(x)
    except Exception: return d

class TelegramDailyReportBuilder:
    def build_text(self, *, trades:Iterable[Dict[str,Any]], rejected:Iterable[Dict[str,Any]], missed:Iterable[Dict[str,Any]]=(), date:str|None=None)->str:
        tr=list(trades or []); rj=list(rejected or []); ms=list(missed or [])
        pnl=sum(_f(t.get('net_pnl') or t.get('pnl')) for t in tr); wins=sum(1 for t in tr if _f(t.get('net_pnl') or t.get('pnl'))>0); losses=sum(1 for t in tr if _f(t.get('net_pnl') or t.get('pnl'))<0)
        best_missed=(ms[-1].get('reason') if ms and isinstance(ms[-1],dict) else 'No replay-confirmed missed setup yet')
        perf='conservative but safe' if len(rj)>len(tr) else 'active with controlled risk'
        return (f"OptionEdge_AI Daily Summary - {date or datetime.now().date().isoformat()}\n"
                f"Trades taken: {len(tr)}\nWins/Losses: {wins}/{losses}\nNet P&L: ₹{pnl:.2f}\nRejected trades: {len(rj)}\nBest missed setup: {best_missed}\nSystem performance: {perf}\nTomorrow focus: wait for clean trend + premium quality + risk confirmation.")
