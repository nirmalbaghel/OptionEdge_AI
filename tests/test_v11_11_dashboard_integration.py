from pathlib import Path

from optionedge_ai.realtime_dashboard.html_page import DASHBOARD_HTML
from optionedge_ai.realtime_dashboard.data_service import RealtimeDashboardDataService


def test_dashboard_has_v1110_intelligence_sections_and_tables():
    required = [
        'id="intelligence"',
        'id="observability"',
        'id="scannerTable"',
        'id="indicatorTable"',
        'id="fusionTable"',
        'id="signalAuditTable"',
        'id="riskControlTable"',
        'id="backtestTable"',
        'id="observabilityTable"',
        'id="chartEventTable"',
        'id="scannerDirectionChart"',
        'id="indicatorScoreChart"',
        'id="tradeGradeChart"',
        'id="riskControlChart"',
        'id="observabilityHealthChart"',
    ]
    missing = [x for x in required if x not in DASHBOARD_HTML]
    assert not missing


def test_dashboard_reads_jsonl_intelligence_logs(tmp_path: Path):
    log_dir = tmp_path / 'logs' / 'decision_fusion'
    log_dir.mkdir(parents=True)
    (log_dir / 'decision_fusion_2026-05-20.jsonl').write_text(
        '{"logged_at":"2026-05-20T10:00:00","instrument":"NIFTY","trade_grade":"A","confidence":82}\n',
        encoding='utf-8',
    )
    svc = RealtimeDashboardDataService(db_url=f'sqlite:///{tmp_path / "missing.db"}', csv_base_path=str(tmp_path / 'logs'))
    payload = svc.dashboard_payload('2026-05-20', '2026-05-20', None, None)
    assert payload['kpis']['decision_fusion_records'] == 1
    assert payload['tables']['recent_decision_fusion'][0]['trade_grade'] == 'A'
