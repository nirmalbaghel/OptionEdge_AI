from pathlib import Path
from types import SimpleNamespace

from optionedge_ai.ai_research import AIShadowDecisionEngine, AIFeatureVector
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService, DashboardPaths


class Settings:
    def __init__(self, base):
        self.base = Path(base)
        self.values = {
            'ai_research.enabled': True,
            'ai_research.authority': 'SHADOW_ONLY',
            'ai_research.feature_store_path': str(self.base / 'ai_research'),
            'ai_research.min_confidence': 0.50,
            'ai_research.drift_lookback': 100,
            'ai_research.drift_threshold': 0.35,
            'storage.csv.base_path': str(self.base),
            'storage.sqlite.url': f'sqlite:///{self.base / "optionedge_ai.db"}',
            'dashboard.benchmark_enabled': False,
            'dashboard.candle_chart.enabled': False,
        }
    def get(self, k, d=None):
        return self.values.get(k, d)


def make_feature(strategy='BULL_CALL_SPREAD'):
    return AIFeatureVector(
        timestamp='2026-05-27T10:00:00', instrument='NIFTY', mode='PAPER', strategy=strategy,
        setup_key='NIFTY|BULL_CALL_SPREAD|TREND_UP', regime='TREND_UP', chart_direction='BULLISH',
        chart_score=82, regime_confidence=78, liquidity_score=86, spread_score=82, oi_score=70,
        iv_rank=45, iv_percentile=52, expected_move_pct=0.85, premium_decay_risk_score=30,
        trade_quality_score=84, rr_ratio=1.8, probability_of_profit=0.56, expected_value=120,
        tail_risk_score=25, expected_slippage_pct=0.22, mtf_alignment_score=80, market_prediction_score=76,
    )


def test_ai_shadow_never_approves_execution_and_persists_features(tmp_path):
    engine = AIShadowDecisionEngine(Settings(tmp_path))
    report = engine.evaluate_feature(make_feature())
    assert report.authority == 'SHADOW_ONLY'
    assert report.approved_for_execution is False
    assert report.recommended_action in {'SUPPORTS_CORE_DECISION', 'OBSERVE_ONLY', 'LOW_CONFIDENCE_OBSERVE', 'REVIEW_EXIT_RISK'}
    assert (tmp_path / 'ai_research' / 'ai_feature_store.csv').exists()
    assert (tmp_path / 'ai_research' / 'ai_shadow_predictions.jsonl').exists()


def test_ai_shadow_flags_risky_false_breakout_context(tmp_path):
    engine = AIShadowDecisionEngine(Settings(tmp_path))
    f = make_feature('BEAR_PUT_SPREAD')
    f.liquidity_score = 20
    f.spread_score = 18
    f.premium_decay_risk_score = 88
    f.expected_slippage_pct = 2.2
    f.chart_score = 42
    report = engine.evaluate_feature(f)
    assert report.false_breakout_probability >= 0.50
    assert report.slippage_risk >= 0.50
    assert report.recommended_action in {'REVIEW_EXIT_RISK', 'LOW_CONFIDENCE_OBSERVE', 'OBSERVE_ONLY'}
    assert report.approved_for_execution is False


def test_dashboard_ai_shadow_page_payload_is_symbol_scoped(tmp_path):
    base = tmp_path
    (base / 'ai_shadow.csv').write_text(
        'timestamp,instrument,strategy,authority,status,recommended_action,confidence,entry_quality,breakout_probability,slippage_risk,false_breakout_probability,reason\n'
        '2026-05-27T10:00:00,NIFTY,BULL_CALL_SPREAD,SHADOW_ONLY,SHADOW_RECORDED,SUPPORTS_CORE_DECISION,0.72,0.68,0.64,0.22,0.25,AI supports core decision\n'
        '2026-05-27T10:01:00,BANKNIFTY,BEAR_PUT_SPREAD,SHADOW_ONLY,SHADOW_RECORDED,LOW_CONFIDENCE_OBSERVE,0.40,0.38,0.30,0.70,0.80,AI warns risk\n',
        encoding='utf-8'
    )
    svc = RealtimeDashboardDataService(db_url=f"sqlite:///{base / 'optionedge_ai.db'}", csv_base_path=str(base), dashboard_config={}, settings=Settings(base))
    payload = svc.dashboard_payload(start=None, end=None, mode=None, instrument='NIFTY')
    page = payload['dashboard_pages']['ai_shadow_intelligence']
    assert page['summary'][0]['symbol'] == 'NIFTY'
    assert all(r.get('instrument') in ('NIFTY', '', None) for r in page['records'])
