from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ChartIntelligenceSnapshot, ChartPatternSignal, OptionChainSnapshot, VolatilitySnapshot
from .candle_pattern_detector import CandlePatternDetector
from .classical_pattern_detector import ClassicalPatternDetector
from .trend_structure_analyzer import TrendStructureAnalyzer
from .breakout_pattern_detector import BreakoutPatternDetector
from .support_resistance_detector import SupportResistanceDetector
from .volume_confirmation_engine import VolumeConfirmationEngine
from .vwap_confirmation_engine import VWAPConfirmationEngine
from .mtf_pattern_alignment import MTFPatternAlignment
from .pattern_confidence_scorer import PatternConfidenceScorer
from .pattern_invalidation_engine import PatternInvalidationEngine
from .option_pattern_context import OptionPatternContext
from .moving_average_alignment import MovingAverageAlignment
from .rsi_context import RSIContext
from .macd_context import MACDContext
from .adx_trend_strength import ADXTrendStrength
from .gap_behavior_analyzer import GapBehaviorAnalyzer
from .trend_exhaustion_detector import TrendExhaustionDetector
from .weak_breakout_classifier import WeakBreakoutClassifier
from .impulse_pullback_classifier import ImpulsePullbackClassifier
from optionedge_ai.smart_money_chart import SmartMoneyChartEngine

class ChartIntelligenceEngine:
    """MTF chart-pattern confirmation layer.

    Design rule: this engine is confirming intelligence, not a standalone trade
    generator. It scores chart context and emits invalidation/target levels for
    entry/exit modules and strategy scorecard.
    """
    def __init__(self, config: Dict[str, Any] | None = None):
        self.config=config or {}
        self.candle=CandlePatternDetector(); self.classical=ClassicalPatternDetector(); self.structure=TrendStructureAnalyzer(); self.breakout=BreakoutPatternDetector(); self.sr=SupportResistanceDetector(); self.volume=VolumeConfirmationEngine(); self.vwap=VWAPConfirmationEngine(); self.mtf=MTFPatternAlignment(); self.conf=PatternConfidenceScorer(); self.invalid=PatternInvalidationEngine(); self.option_ctx=OptionPatternContext(); self.ma=MovingAverageAlignment(); self.rsi=RSIContext(); self.macd=MACDContext(); self.adx=ADXTrendStrength(); self.gap=GapBehaviorAnalyzer(); self.exhaust=TrendExhaustionDetector(); self.weak_breakout=WeakBreakoutClassifier(); self.phase=ImpulsePullbackClassifier(); self.smc=SmartMoneyChartEngine((self.config or {}).get('smart_money_chart', {}))
    def analyze(self, instrument: str, mtf_candles: Dict[str, List[Dict[str, Any]]], chain: OptionChainSnapshot, vol: VolatilitySnapshot) -> ChartIntelligenceSnapshot:
        if not self.config.get('enabled', True):
            return ChartIntelligenceSnapshot(datetime.now(), instrument, approved=False, warnings=['Chart intelligence disabled by config'])
        if not mtf_candles:
            return ChartIntelligenceSnapshot(datetime.now(), instrument, approved=False, warnings=['No MTF candle data available from live source'])
        signals_by_tf: Dict[str,List[ChartPatternSignal]]={}
        sr_by_tf={}; volume_by_tf={}; vwap_by_tf={}; indicators_by_tf={}; price_action_by_tf={}
        for tf,candles in mtf_candles.items():
            if len(candles)<3: continue
            sr_info=self.sr.detect(candles); vol_info=self.volume.score(candles); vwap_info=self.vwap.analyze(candles)
            sr_by_tf[tf]=sr_info; volume_by_tf[tf]=vol_info; vwap_by_tf[tf]=vwap_info
            sigs=[]
            sigs += self.candle.detect(tf,candles)
            sigs += self.classical.detect(tf,candles)
            sigs += self.structure.analyze(tf,candles)
            sigs += self.breakout.detect(tf,candles,sr_info)
            # Level-1 technical indicator intelligence
            indicator_info = {
                'moving_average': self.ma.analyze(tf, candles),
                'rsi': self.rsi.analyze(tf, candles),
                'macd': self.macd.analyze(tf, candles),
                'adx': self.adx.analyze(tf, candles),
            }
            indicators_by_tf[tf] = indicator_info
            sigs += self.ma.signals(tf, candles)
            sigs += self.rsi.signals(tf, candles)
            sigs += self.macd.signals(tf, candles)
            sigs += self.adx.signals(tf, candles)
            # Level-2 price-action phase / quality intelligence
            price_action_info = {
                'gap': self.gap.analyze(tf, candles),
                'exhaustion': self.exhaust.analyze(tf, candles),
                'weak_breakout': self.weak_breakout.analyze(tf, candles, sr_info, vol_info),
                'phase': self.phase.analyze(tf, candles),
            }
            price_action_by_tf[tf] = price_action_info
            sigs += self.gap.signals(tf, candles)
            sigs += self.exhaust.signals(tf, candles)
            sigs += self.weak_breakout.signals(tf, candles, sr_info, vol_info)
            sigs += self.phase.signals(tf, candles)
            # VWAP Reclaim/Rejection as institutional structure signals
            if vwap_info.get('state')=='VWAP_RECLAIM':
                sigs.append(ChartPatternSignal('VWAP Reclaim','MARKET_STRUCTURE',tf,'BULLISH',67,float(candles[-1]['close']),vwap_info.get('vwap'),None, vwap_confirmed=True, reasons=['Close reclaimed VWAP']))
            if vwap_info.get('state')=='VWAP_REJECTION':
                sigs.append(ChartPatternSignal('VWAP Rejection','MARKET_STRUCTURE',tf,'BEARISH',67,float(candles[-1]['close']),vwap_info.get('vwap'),None, vwap_confirmed=True, reasons=['Close rejected below VWAP']))
            signals_by_tf[tf]=sigs
        alignment=self.mtf.align(signals_by_tf, self.config.get('primary_timeframe','5m'), self.config.get('higher_timeframe','15m'))
        direction=str(alignment['direction'])
        # add option-specific context after direction known
        for tf,candles in mtf_candles.items():
            signals_by_tf.setdefault(tf,[]).extend(self.option_ctx.evaluate(tf,direction,candles,chain,vol))
        smc_context = self.smc.analyze(mtf_candles)
        smc_signals = self.smc.signals(smc_context)
        if smc_signals:
            signals_by_tf.setdefault('SMART_MONEY', []).extend(smc_signals)
        all_signals=[s for arr in signals_by_tf.values() for s in arr]
        volume_score=sum(x.get('score',50) for x in volume_by_tf.values())/max(len(volume_by_tf),1) if volume_by_tf else 50
        vwap_score=sum(x.get('score',50) for x in vwap_by_tf.values())/max(len(vwap_by_tf),1) if vwap_by_tf else 50
        sr_score=sum(x.get('confidence',50) for x in sr_by_tf.values())/max(len(sr_by_tf),1) if sr_by_tf else 50
        conf=self.conf.score(all_signals, volume_score, vwap_score, sr_score, bool(self.config.get('require_mtf_confirmation', True)), bool(alignment.get('aligned')))
        inv=self.invalid.derive(all_signals, direction)
        breakout_score=sum(s.confidence for s in all_signals if 'Breakout' in s.pattern_name or 'Breakdown' in s.pattern_name)/max(len([s for s in all_signals if 'Breakout' in s.pattern_name or 'Breakdown' in s.pattern_name]),1) if all_signals else 0
        retest_score=sum(s.confidence for s in all_signals if 'Retest' in s.pattern_name)/max(len([s for s in all_signals if 'Retest' in s.pattern_name]),1) if all_signals else 0
        warnings=[]
        if smc_context.get('hard_reject_flag'):
            warnings.append('Smart Money major-conflict flag active; eligibility gate may reject conflicting trades')
        if self.config.get('reject_low_confidence_patterns', True) and not conf['approved']:
            warnings.append('Chart confirmation below configured confidence threshold')
        return ChartIntelligenceSnapshot(
            datetime.now(), instrument, final_direction=direction, chart_score=float(conf['score']), confidence=float(conf['score']), mtf_alignment_score=float(alignment['confidence']), breakout_score=round(breakout_score,2), retest_score=round(retest_score,2), support_resistance_score=round(sr_score,2), vwap_score=round(vwap_score,2), volume_score=round(volume_score,2), invalidation_level=inv['invalidation_level'], target_level=inv['target_level'], approved=bool(conf['approved']), signals=sorted(all_signals, key=lambda s: s.confidence, reverse=True)[: self.config.get('max_logged_signals',30)], reasons=list(alignment['reasons'])+conf['reasons'], warnings=warnings, metadata={'signals_by_timeframe':{tf:len(sigs) for tf,sigs in signals_by_tf.items()}, 'sr_by_timeframe':sr_by_tf, 'volume_by_timeframe':volume_by_tf, 'vwap_by_timeframe':vwap_by_tf, 'invalidation_rules':inv['rules'], 'directional_scores':alignment['scores'], 'indicator_context':indicators_by_tf, 'price_action_context':price_action_by_tf, 'smart_money_chart':smc_context, 'smc_score_adjustment':smc_context.get('adjustment',0), 'smc_rejection_impact':{'hard_reject_flag': smc_context.get('hard_reject_flag', False), 'major_conflict_direction': smc_context.get('major_conflict_direction','NONE'), 'mode': smc_context.get('mode','BALANCED')}}
        )
