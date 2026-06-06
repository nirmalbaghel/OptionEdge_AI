from __future__ import annotations
from typing import Any, Dict, List, Optional


def _close(c): return float(c.get('close') or 0.0)
def _high(c): return float(c.get('high') or 0.0)
def _low(c): return float(c.get('low') or 0.0)

def sma(values: List[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period: return None
    return sum(values[-period:]) / period

def ema(values: List[float], period: int) -> Optional[float]:
    if period <= 0 or len(values) < period: return None
    k = 2.0 / (period + 1.0)
    e = sum(values[:period]) / period
    for v in values[period:]:
        e = (v * k) + (e * (1.0 - k))
    return e

def true_range(prev_close: float, high: float, low: float) -> float:
    return max(high-low, abs(high-prev_close), abs(low-prev_close))

def atr(candles: List[Dict[str, Any]], period: int = 14) -> Optional[float]:
    if len(candles) < period + 1: return None
    trs=[]
    for i in range(1, len(candles)):
        trs.append(true_range(_close(candles[i-1]), _high(candles[i]), _low(candles[i])))
    return sma(trs, period)

def rsi(values: List[float], period: int = 14) -> Optional[float]:
    if len(values) < period + 1: return None
    gains=[]; losses=[]
    for i in range(1, len(values)):
        d=values[i]-values[i-1]
        gains.append(max(d,0.0)); losses.append(max(-d,0.0))
    avg_gain=sma(gains, period); avg_loss=sma(losses, period)
    if avg_gain is None or avg_loss is None: return None
    if avg_loss == 0: return 100.0
    rs=avg_gain/avg_loss
    return 100.0 - (100.0/(1.0+rs))

def macd(values: List[float], fast:int=12, slow:int=26, signal:int=9) -> Dict[str, Optional[float]]:
    if len(values) < slow + signal: return {'macd':None,'signal':None,'histogram':None}
    ema_fast=[]; ema_slow=[]
    for i in range(len(values)):
        sub=values[:i+1]
        ef=ema(sub, fast); es=ema(sub, slow)
        if ef is not None and es is not None:
            ema_fast.append(ef); ema_slow.append(es)
    line=[f-s for f,s in zip(ema_fast[-len(ema_slow):], ema_slow)]
    sig=ema(line, signal)
    if not line or sig is None: return {'macd':None,'signal':None,'histogram':None}
    return {'macd':line[-1], 'signal':sig, 'histogram':line[-1]-sig}

def adx(candles: List[Dict[str,Any]], period:int=14) -> Dict[str, Optional[float]]:
    if len(candles) < period + 2: return {'adx':None,'plus_di':None,'minus_di':None}
    plus_dm=[]; minus_dm=[]; trs=[]
    for i in range(1,len(candles)):
        up=_high(candles[i])-_high(candles[i-1])
        down=_low(candles[i-1])-_low(candles[i])
        plus_dm.append(up if up>down and up>0 else 0.0)
        minus_dm.append(down if down>up and down>0 else 0.0)
        trs.append(true_range(_close(candles[i-1]), _high(candles[i]), _low(candles[i])))
    tr=sma(trs, period) or 0.0
    if tr == 0: return {'adx':None,'plus_di':None,'minus_di':None}
    pdi=100.0*(sma(plus_dm, period) or 0.0)/tr
    mdi=100.0*(sma(minus_dm, period) or 0.0)/tr
    dx=[]
    for i in range(period, len(trs)):
        tr_i=sum(trs[i-period:i])/period
        if tr_i == 0: continue
        p=100.0*sum(plus_dm[i-period:i])/period/tr_i
        m=100.0*sum(minus_dm[i-period:i])/period/tr_i
        if p+m: dx.append(100.0*abs(p-m)/(p+m))
    return {'adx':sma(dx, period) if len(dx)>=period else (dx[-1] if dx else None), 'plus_di':pdi, 'minus_di':mdi}

def closes(candles): return [_close(c) for c in candles]
