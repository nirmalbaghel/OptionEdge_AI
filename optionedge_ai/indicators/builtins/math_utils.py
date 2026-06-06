from __future__ import annotations
from typing import Any, Dict, Iterable, List

def closes(candles): return [float(c.get('close', c.get('ltp',0)) or 0) for c in candles or []]
def highs(candles): return [float(c.get('high', c.get('close',0)) or 0) for c in candles or []]
def lows(candles): return [float(c.get('low', c.get('close',0)) or 0) for c in candles or []]
def volumes(candles): return [float(c.get('volume',0) or 0) for c in candles or []]
def sma(vals, period):
    vals=list(vals); period=max(int(period),1)
    return sum(vals[-period:])/min(len(vals),period) if vals else 0.0
def ema(vals, period):
    vals=list(vals); period=max(int(period),1)
    if not vals: return 0.0
    k=2/(period+1); e=vals[0]
    for v in vals[1:]: e=v*k+e*(1-k)
    return e
