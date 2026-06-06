from __future__ import annotations

import json
import re
from pathlib import Path

from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService
from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML


def test_phase2_decision_truth_page_and_nav_exist() -> None:
    required = [
        'data-page="decisiontruth"',
        'id="page-decisiontruth"',
        'Decision Truth Journey',
        'Strategy Construction Truth',
        'Expiry Decision',
        'Strike Candidate Ranking',
        'Executable Pricing / RR Truth',
        'Direction vs Tradable Opportunity',
        'Late Entry Detector',
        'Exit Truth / Spread Value Truth',
        'Backtest Truth',
        'Loss Attribution',
        'Decision Latency',
        'renderDecisionTruthOutputs',
    ]
    for text in required:
        assert text in DASHBOARD_HTML


def test_phase2_dashboard_has_no_duplicate_new_decision_truth_ids() -> None:
    ids = re.findall(r'id="([^"]+)"', DASHBOARD_HTML)
    targets = [x for x in ids if x.startswith(('decisionTruth', 'strategyConstructionTruth', 'expiryDecisionTruth', 'strikeCandidateTruth', 'executablePricingTruth', 'tradableOpportunityTruth', 'lateEntryTruth', 'exitTruthTable', 'backtestTruthTable', 'lossAttributionTruth', 'decisionLatencyTruth'))]
    assert len(targets) == len(set(targets))


def test_phase2_proxy_warning_is_hardcoded_for_empty_or_proxy_backtest_truth() -> None:
    assert 'Index-proxy estimate only. This is not exact option premium P&L.' in DASHBOARD_HTML
    assert 'fake_dummy_values' in DASHBOARD_HTML
    assert 'decision_recompute_from_dashboard' in DASHBOARD_HTML


def test_phase2_data_service_exposes_read_only_decision_truth_page(tmp_path: Path) -> None:
    logs = tmp_path / 'logs'
    dt_dir = logs / 'decision_truth'
    dt_dir.mkdir(parents=True)
    (dt_dir / 'decision_truth_2026-05-30.jsonl').write_text(
        json.dumps({
            'timestamp': '2026-05-30T10:00:00',
            'symbol': 'NIFTY',
            'market_view': 'BULLISH',
            'tradable_opportunity_status': 'TRADE_WORTHY',
            'final_decision': 'APPROVED',
            'selected_strategy': 'bull_call_spread',
            'selected_expiry': '2026-06-04',
            'selected_strikes': '24000/24100',
            'executable_rr': 1.8,
            'backtest_truth_mode': 'REAL_OPTION_PREMIUM_BACKTEST',
        }) + '\n',
        encoding='utf-8',
    )
    svc = RealtimeDashboardDataService(db_url=f'sqlite:///{tmp_path / "missing.db"}', csv_base_path=str(logs))
    payload = svc.dashboard_payload('2026-05-30', '2026-05-30', 'ALL', 'NIFTY')
    page = payload['dashboard_pages']['decision_truth_outputs']
    assert page['summary'][0]['market_view'] == 'BULLISH'
    assert page['summary'][0]['tradable_opportunity_status'] == 'TRADE_WORTHY'
    assert page['summary'][0]['backtest_truth_mode'] == 'REAL_OPTION_PREMIUM_BACKTEST'
    assert page['data_contract'][0]['decision_recompute_from_dashboard'] == 'NO'
    assert page['data_contract'][0]['broker_fetch_from_dashboard'] == 'NO'


def test_phase2_data_service_empty_state_does_not_fabricate_market_values(tmp_path: Path) -> None:
    svc = RealtimeDashboardDataService(db_url=f'sqlite:///{tmp_path / "missing.db"}', csv_base_path=str(tmp_path / 'logs'))
    payload = svc.dashboard_payload('2026-05-30', '2026-05-30', 'ALL', 'NIFTY')
    summary = payload['dashboard_pages']['decision_truth_outputs']['summary'][0]
    assert summary['status'] == 'NO_DECISION_TRUTH_LOG_YET'
    assert 'No fake truth row' in summary['warning']
    assert summary['selected_expiry'] == ''
    assert summary['executable_rr'] == ''
