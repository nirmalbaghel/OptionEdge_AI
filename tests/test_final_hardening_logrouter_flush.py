from pathlib import Path

from optionedge_ai.logging_store.log_router import LogRouter


class _Settings:
    def __init__(self, data):
        self.data = data
    def get(self, dotted, default=None):
        return self.data.get(dotted, default)


def test_logrouter_flush_drains_async_hot_path_and_mirrors(tmp_path: Path):
    settings = _Settings({
        "logging.hot_path_async.enabled": True,
        "unified_truth.market_fast_mode": True,
        "unified_truth.mirror_write_mode": "background",
    })
    router = LogRouter("CSV", str(tmp_path), settings=settings)
    try:
        result = router.log("decision_summary", {"decision_id": "D-FLUSH", "instrument": "NIFTY", "snapshot_id": "S-FLUSH"})
        assert result in {"QUEUED_ASYNC", "ASYNC_QUEUE_FULL_DROPPED"}
        metrics = router.flush(timeout=3.0)
        assert metrics["hot_path_queue_size"] == 0
        assert metrics["mirror_queue_size"] == 0
        assert list((tmp_path / "decision_summary").glob("decision_summary_*.csv"))
        assert list((tmp_path / "unified_freshness_latency_truth").glob("*.csv"))
    finally:
        router.shutdown()


def test_logrouter_default_is_deterministic_for_unit_tests(tmp_path: Path):
    router = LogRouter("CSV", str(tmp_path))
    router.log("decision_summary", {"decision_id": "D-SYNC", "instrument": "NIFTY", "snapshot_id": "S-SYNC"})
    assert list((tmp_path / "decision_summary").glob("decision_summary_*.csv"))
    assert list((tmp_path / "unified_freshness_latency_truth").glob("*.csv"))
