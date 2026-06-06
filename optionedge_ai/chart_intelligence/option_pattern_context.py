from __future__ import annotations
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartPatternSignal, OptionChainSnapshot, VolatilitySnapshot
class OptionPatternContext:
    def evaluate(self, timeframe: str, direction: str, candles: List[Dict[str, Any]], chain: OptionChainSnapshot, vol: VolatilitySnapshot) -> List[ChartPatternSignal]:
        out=[]
        if len(candles)<5: return out
        close=float(candles[-1]['close']); prev_high=max(float(c['high']) for c in candles[-5:-1]); prev_low=min(float(c['low']) for c in candles[-5:-1])
        chain_intel=chain.metadata.get('chain_intelligence') if isinstance(chain.metadata, dict) else None
        oi_conf=float(getattr(chain_intel,'support_resistance_confidence',chain.oi_score) if chain_intel else chain.oi_score)
        if close>prev_high and direction=='BULLISH' and oi_conf>=55:
            out.append(ChartPatternSignal('Spot breakout + option premium breakout','OPTION_CONTEXT',timeframe,'BULLISH',72,close,prev_high, getattr(chain_intel,'expected_move_high',None) if chain_intel else None, reasons=['Spot breakout aligned with OI/chain confidence']))
        if close<prev_low and direction=='BEARISH' and oi_conf>=55:
            out.append(ChartPatternSignal('Spot breakdown + option premium breakdown','OPTION_CONTEXT',timeframe,'BEARISH',72,close,prev_low, getattr(chain_intel,'expected_move_low',None) if chain_intel else None, reasons=['Spot breakdown aligned with OI/chain confidence']))
        if getattr(chain_intel,'writing_unwinding_score',50)>=58 and close>prev_high:
            out.append(ChartPatternSignal('OI unwinding + price breakout','OPTION_CONTEXT',timeframe,'BULLISH',70,close,prev_high,None, reasons=['OI unwinding/writing score supports breakout continuation']))
        if vol.volatility_state in {'IV_EXPANSION','FAVOR_BUYING','HIGH_IV'} and close>prev_high:
            out.append(ChartPatternSignal('Premium expansion + IV expansion','OPTION_CONTEXT',timeframe,'BULLISH',66,close,prev_high,None, reasons=['Breakout with volatility expansion context']))
        if chain.metadata.get('atm_volume_spike'):
            out.append(ChartPatternSignal('ATM option volume spike','OPTION_CONTEXT',timeframe,direction if direction in {'BULLISH','BEARISH'} else 'NEUTRAL',64,close,None,None, reasons=['ATM option volume spike detected by chain metadata']))
        return out
