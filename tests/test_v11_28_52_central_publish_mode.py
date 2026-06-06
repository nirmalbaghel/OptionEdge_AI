from __future__ import annotations

import csv
from pathlib import Path

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth import UnifiedTruthPublishClassifier


def _read_rows(path: Path):
    with path.open(newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


def test_log_router_stamps_shared_records_with_truth_id_and_layer(tmp_path: Path):
    logs = LogRouter('CSV', str(tmp_path))
    logs.log('decision_summary', {
        'decision_id': 'DEC-1',
        'trade_id': 'NO_TRADE',
        'snapshot_id': 'SNAP-1',
        'instrument': 'BANKNIFTY',
        'status': 'NO_TRADE',
        'reason': 'TEST_REJECT',
    })
    day_files = list((tmp_path / 'decision_summary').glob('decision_summary_*.csv'))
    assert day_files
    rows = _read_rows(day_files[0])
    assert rows[0]['truth_id'].startswith('UTH-')
    assert rows[0]['truth_layer'] == 'DECISION_EXPLANATION_TRUTH'
    assert rows[0]['truth_publish_mode'] == 'CENTRAL_PUBLISH_MODE'
    assert rows[0]['fake_dummy_data'] in {'False', 'false', '0'}


def test_log_router_mirrors_records_to_unified_publish_categories(tmp_path: Path):
    logs = LogRouter('CSV', str(tmp_path))
    logs.log('option_chain', {
        'decision_id': 'DEC-2',
        'trade_id': 'NO_TRADE',
        'snapshot_id': 'SNAP-2',
        'instrument': 'NIFTY',
        'strike': 23000,
        'call_ltp': 100.5,
        'put_ltp': 82.25,
    })
    central_files = list((tmp_path / 'unified_central_publish_records').glob('unified_central_publish_records_*.csv'))
    layer_files = list((tmp_path / 'unified_published_option_chain_truth').glob('unified_published_option_chain_truth_*.csv'))
    assert central_files
    assert layer_files
    central = _read_rows(central_files[0])[0]
    layer = _read_rows(layer_files[0])[0]
    assert central['truth_layer'] == 'OPTION_CHAIN_DATA_TRUTH'
    assert central['source_category'] == 'option_chain'
    assert central['truth_id'] == layer['truth_id']
    assert central['publish_mode'] == 'CENTRAL_PUBLISH_MODE'


def test_same_decision_snapshot_gets_same_truth_id_across_categories():
    c = UnifiedTruthPublishClassifier()
    base = {'decision_id': 'DEC-3', 'trade_id': 'NO_TRADE', 'snapshot_id': 'SNAP-3', 'instrument': 'BANKNIFTY'}
    assert c.build_truth_id('decision_summary', base) == c.build_truth_id('alerts', base)
    stamped = c.stamp_record('capital_events', dict(base))
    assert stamped['truth_layer'] == 'RISK_CAPITAL_TRUTH'
    assert stamped['truth_id'].startswith('UTH-')
