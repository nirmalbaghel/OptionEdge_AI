from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List
from optionedge_ai.global_context.global_risk_score import GlobalRiskScoreEngine, GlobalContextSnapshot
from optionedge_ai.institutional_activity.institutional_bias_score import InstitutionalBiasEngine, InstitutionalActivitySnapshot
from optionedge_ai.order_flow.order_flow_score import OrderFlowEngine, OrderFlowSnapshot
from optionedge_ai.market_profile.market_profile_engine import MarketProfileEngine, MarketProfileSnapshot
from optionedge_ai.buyer_seller_intelligence.buyer_seller_decision_engine import BuyerSellerDecisionEngine, BuyerSellerSnapshot
from optionedge_ai.pre_market.market_bias_builder import MarketBiasBuilder, MarketBiasSnapshot
from optionedge_ai.pre_market.daily_trade_plan_builder import DailyTradePlanBuilder, DailyTradePlan
from optionedge_ai.pre_market.pre_market_report_generator import PreMarketReportGenerator, PreMarketReport

@dataclass
class ProfessionalContextSnapshot:
    timestamp: datetime
    global_context: GlobalContextSnapshot
    institutional_activity: InstitutionalActivitySnapshot
    order_flow: OrderFlowSnapshot
    market_profile: MarketProfileSnapshot
    buyer_seller: BuyerSellerSnapshot
    market_bias: MarketBiasSnapshot
    daily_plan: DailyTradePlan
    pre_market_report: PreMarketReport
    composite_score: float
    permission: str
    reasons: List[str] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

class ProfessionalContextEngine:
    """Combines all professional workflow layers into one decision context.

    v11.2: missing external context is explicit and not silently treated as
    neutral. Neutral values are allowed only when configured or when rows are
    present and actually neutral.
    """
    def __init__(self, settings):
        cfg = settings.get('global_context', {}) or {}
        inst = settings.get('institutional_activity', {}) or {}
        self.global_engine = GlobalRiskScoreEngine(cfg)
        self.institutional = InstitutionalBiasEngine(inst.get('cash_path'), inst.get('derivatives_path'))
        self.order_flow = OrderFlowEngine()
        self.market_profile = MarketProfileEngine()
        self.buyer_seller = BuyerSellerDecisionEngine()
        self.bias = MarketBiasBuilder()
        self.plan = DailyTradePlanBuilder()
        self.report = PreMarketReportGenerator()
        self.bucket_size = float(settings.get('market_profile.bucket_size', 50.0))
        self.treat_missing_as_neutral = bool(settings.get('professional_context.treat_missing_external_data_as_neutral', False))

    def build(self, instrument: str, market, chain, vol, news, chart, mtf: Dict[str, List[Dict[str, Any]]]) -> ProfessionalContextSnapshot:
        candles = mtf.get('5m') or mtf.get('3m') or mtf.get('1m') or []
        global_ctx = self.global_engine.snapshot()
        institutional_ctx = self.institutional.snapshot()
        order_flow_ctx = self.order_flow.snapshot(chain.strikes, candles)
        profile_ctx = self.market_profile.snapshot(candles, self.bucket_size)
        buyer_seller_ctx = self.buyer_seller.snapshot(vol, chart, order_flow_ctx, chain, news)
        bias_ctx = self.bias.build(global_ctx, institutional_ctx, news)
        plan_ctx = self.plan.build(bias_ctx, profile_ctx, chain)
        report_ctx = self.report.generate(plan_ctx, global_ctx, institutional_ctx)
        missing = self._missing_context(global_ctx, institutional_ctx)
        composite = round(global_ctx.global_risk_score*.20 + institutional_ctx.score*.20 + order_flow_ctx.score*.20 + profile_ctx.score*.12 + buyer_seller_ctx.buyer_score*.14 + buyer_seller_ctx.seller_score*.14, 2)
        confidence = max(0.0, min(100.0, 100.0 - len(missing) * 10.0))
        permission = 'BLOCK' if global_ctx.trade_permission == 'BLOCK_HIGH_RISK' else 'REDUCE_SIZE' if plan_ctx.max_risk_multiplier < 1 else 'ALLOW'
        if missing and not self.treat_missing_as_neutral:
            permission = 'REDUCE_SIZE' if permission == 'ALLOW' else permission
        reasons = global_ctx.reasons + institutional_ctx.reasons + order_flow_ctx.reasons[:4] + profile_ctx.reasons + buyer_seller_ctx.reasons[:4]
        if missing:
            reasons.append('Missing professional context inputs: ' + ', '.join(missing))
        return ProfessionalContextSnapshot(
            datetime.now(), global_ctx, institutional_ctx, order_flow_ctx, profile_ctx, buyer_seller_ctx,
            bias_ctx, plan_ctx, report_ctx, composite, permission, reasons,
            {'instrument': instrument, 'spot': market.spot_price, 'missing_context': missing, 'context_confidence': confidence, 'treat_missing_as_neutral': self.treat_missing_as_neutral},
        )

    def _missing_context(self, global_ctx, institutional_ctx) -> List[str]:
        missing: List[str] = []
        for key, sig in (global_ctx.signals or {}).items():
            row = ((sig or {}).get('metadata') or {}).get('row') or {}
            value = float((sig or {}).get('value') or 0)
            prev = float((sig or {}).get('previous') or 0)
            chg = float((sig or {}).get('change_pct') or 0)
            if not row and value == 0 and prev == 0 and chg == 0:
                label = 'INDIA_VIX_DATA_MISSING' if key == 'vix' else f'{key.upper()}_CONTEXT_DATA_MISSING'
                missing.append(label)
        imeta = institutional_ctx.metadata or {}
        pctx = imeta.get('participant_context') or {}
        record = (pctx.get('metadata') or {}).get('record') or {}
        if not record or all(float(record.get(k) or 0) == 0 for k in ('fii_cash','dii_cash','fii_index_futures_net','fii_index_options_net','client_index_options_net','proprietary_index_options_net')):
            missing.append('INSTITUTIONAL_DATA_MISSING')
        return missing
