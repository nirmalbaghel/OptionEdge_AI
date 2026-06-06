from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal

class CandlePatternDetector:
    """Deterministic candlestick detector with confidence scores.

    Candles are dictionaries with open/high/low/close/volume/date keys.
    This detector avoids magical pattern claims: every signal has trigger,
    invalidation and reasons for audit/replay.
    """
    def detect(self, timeframe: str, candles: List[Dict[str, Any]]) -> List[ChartPatternSignal]:
        if len(candles) < 3:
            return []
        c1, c2, c3 = candles[-3], candles[-2], candles[-1]
        out: List[ChartPatternSignal] = []
        o,h,l,c = self._ohlc(c3)
        po,ph,pl,pc = self._ohlc(c2)
        body = abs(c-o); rng = max(h-l, 1e-9)
        upper = h-max(o,c); lower = min(o,c)-l
        avg_range = sum(max(float(x.get('high',0))-float(x.get('low',0)), 0.0) for x in candles[-10:]) / max(min(len(candles),10),1)
        vol_ok = self._volume_confirmed(candles)
        # doji
        if body/rng <= 0.12:
            out.append(self._sig('Doji','CANDLE',timeframe,'NEUTRAL',48,o,l,h,vol_ok,[f'Body/range {body/rng:.2f} indicates indecision']))
        # marubozu
        if body/rng >= 0.72 and upper/rng < 0.15 and lower/rng < 0.15:
            direction='BULLISH' if c>o else 'BEARISH'
            out.append(self._sig('Marubozu','CANDLE',timeframe,direction,68,c,l if direction=='BULLISH' else h,c+(avg_range if direction=='BULLISH' else -avg_range),vol_ok,['Large body with tiny wicks']))
        # engulfing
        if pc < po and c > o and o <= pc and c >= po:
            out.append(self._sig('Bullish Engulfing','CANDLE',timeframe,'BULLISH',72,c,min(l,pl),c+avg_range,vol_ok,['Bull candle engulfed previous bear body']))
        if pc > po and c < o and o >= pc and c <= po:
            out.append(self._sig('Bearish Engulfing','CANDLE',timeframe,'BEARISH',72,c,max(h,ph),c-avg_range,vol_ok,['Bear candle engulfed previous bull body']))
        # hammer / shooting star
        if lower/rng >= 0.55 and body/rng <= 0.35:
            out.append(self._sig('Hammer','CANDLE',timeframe,'BULLISH',62,h,l,h+avg_range,vol_ok,['Long lower wick rejection']))
        if upper/rng >= 0.55 and body/rng <= 0.35:
            out.append(self._sig('Shooting Star','CANDLE',timeframe,'BEARISH',62,l,h,l-avg_range,vol_ok,['Long upper wick rejection']))
        # inside bar / pin bar
        if h < ph and l > pl:
            out.append(self._sig('Inside Bar','CANDLE',timeframe,'NEUTRAL',55,None,l,h,vol_ok,['Current candle inside previous range']))
        if max(upper, lower)/rng >= 0.6 and body/rng <= 0.28:
            direction = 'BULLISH' if lower > upper else 'BEARISH'
            out.append(self._sig('Pin Bar','CANDLE',timeframe,direction,63,c,l if direction=='BULLISH' else h,c+(avg_range if direction=='BULLISH' else -avg_range),vol_ok,['Pin bar rejection candle']))
        # morning/evening star approximation
        oo,oh,ol,oc = self._ohlc(c1)
        mid_prev = (oo+oc)/2
        if oc < oo and abs(pc-po) < abs(oc-oo)*0.6 and c > o and c > mid_prev:
            out.append(self._sig('Morning Star','CANDLE',timeframe,'BULLISH',70,c,min(ol,pl,l),c+avg_range,vol_ok,['Three-candle bullish reversal structure']))
        if oc > oo and abs(pc-po) < abs(oc-oo)*0.6 and c < o and c < mid_prev:
            out.append(self._sig('Evening Star','CANDLE',timeframe,'BEARISH',70,c,max(oh,ph,h),c-avg_range,vol_ok,['Three-candle bearish reversal structure']))
        return out

    def _ohlc(self, x):
        return float(x.get('open',0)), float(x.get('high',0)), float(x.get('low',0)), float(x.get('close',0))
    def _volume_confirmed(self, candles):
        if len(candles) < 10: return False
        v=float(candles[-1].get('volume') or 0); avg=sum(float(c.get('volume') or 0) for c in candles[-10:-1])/9
        return avg>0 and v >= avg*1.15
    def _sig(self, name, group, tf, direction, confidence, trigger, inv, target, vol, reasons):
        return ChartPatternSignal(name, group, tf, direction, float(confidence), trigger, inv, target, vol, False, reasons)
