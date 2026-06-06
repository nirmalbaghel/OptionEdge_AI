from __future__ import annotations

import tempfile
import time
from pathlib import Path

from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.external_context.auto_context_updater import ExternalContextAutoUpdater


class Settings:
    def __init__(self, data=None):
        self.data = data or {}
    def get(self, dotted, default=None):
        cur = self.data
        for part in dotted.split('.'):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


def test_decision_summary_is_queued_not_written_by_scan_thread():
    with tempfile.TemporaryDirectory() as td:
        settings = Settings({
            'logging': {'hot_path_async': {'enabled': True, 'flush_interval_seconds': 0.05, 'flush_batch_size': 50}},
            'unified_truth': {'mirror_enabled': False},
        })
        router = LogRouter('CSV', td, settings=settings)
        started = time.perf_counter()
        result = router.log('decision_summary', {
            'schema_version': 'x', 'decision_id': 'D1', 'trade_id': 'NO_TRADE', 'snapshot_id': 'S1',
            'timestamp': '2026-05-29T15:30:00', 'instrument': 'BANKNIFTY', 'status': 'NO_TRADE'
        })
        elapsed_ms = (time.perf_counter() - started) * 1000
        assert result == 'QUEUED_ASYNC'
        assert elapsed_ms < 20
        # allow single writer to drain
        deadline = time.time() + 2
        path = Path(td) / 'decision_summary'
        while time.time() < deadline:
            if list(path.glob('*.csv')):
                break
            time.sleep(0.02)
        router.shutdown()
        assert list(path.glob('*.csv'))


def test_execution_category_remains_force_sync():
    with tempfile.TemporaryDirectory() as td:
        settings = Settings({'logging': {'hot_path_async': {'enabled': True}}, 'unified_truth': {'mirror_enabled': False}})
        router = LogRouter('CSV', td, settings=settings)
        result = router.log('executions', {
            'schema_version': 'x', 'decision_id': 'D2', 'trade_id': 'T1', 'snapshot_id': 'S2',
            'timestamp': '2026-05-29T15:30:00', 'instrument': 'NIFTY', 'status': 'NO_EXECUTION'
        })
        router.shutdown()
        assert result != 'QUEUED_ASYNC'
        assert list((Path(td) / 'executions').glob('*.csv'))


def test_csv_store_header_cache_avoids_full_rewrite_common_path():
    with tempfile.TemporaryDirectory() as td:
        settings = Settings({'unified_truth': {'mirror_enabled': False}, 'logging': {'hot_path_async': {'enabled': False}}})
        router = LogRouter('CSV', td, settings=settings)
        for i in range(50):
            router.log('decision_summary', {
                'schema_version': 'x', 'decision_id': f'D{i}', 'trade_id': 'NO_TRADE', 'snapshot_id': f'S{i}',
                'timestamp': '2026-05-29T15:30:00', 'instrument': 'NIFTY', 'status': 'NO_TRADE', 'same_col': i,
            })
        router.shutdown()
        files = list((Path(td) / 'decision_summary').glob('*.csv'))
        assert files and files[0].read_text(encoding='utf-8').count('\n') >= 51


def test_participant_oi_candidate_urls_use_weekday_lookback_and_multiple_archives():
    settings = Settings({'auto_context_update': {'lookback_days': 10, 'timeout_seconds': 1}, 'storage': {'csv': {'base_path': 'data/logs'}}})
    updater = ExternalContextAutoUpdater(settings)
    urls = updater._participant_oi_candidate_urls()
    assert urls
    assert any('nsearchives.nseindia.com' in u for u in urls)
    assert any('archives.nseindia.com' in u for u in urls)
    assert len(urls) >= 4


if __name__ == '__main__':
    test_decision_summary_is_queued_not_written_by_scan_thread()
    test_execution_category_remains_force_sync()
    test_csv_store_header_cache_avoids_full_rewrite_common_path()
    test_participant_oi_candidate_urls_use_weekday_lookback_and_multiple_archives()
    print({'passed': 4})
