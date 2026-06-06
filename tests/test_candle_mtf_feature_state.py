from __future__ import annotations

from datetime import datetime, timedelta
from pathlib import Path

from optionedge_ai.state_store import CandleStateBuilder, FeatureStateStore, MTFStateStore


def _candles(count: int = 10) -> list[dict[str, object]]:
    start = datetime(2026, 6, 6, 9, 15)
    rows: list[dict[str, object]] = []
    for idx in range(count):
        base = 100.0 + idx
        rows.append(
            {
                "date": (start + timedelta(minutes=idx)).isoformat(),
                "open": base,
                "high": base + 2.0,
                "low": base - 1.0,
                "close": base + 1.0,
                "volume": 1000 + idx,
            }
        )
    return rows


def test_candle_state_builder_builds_mtf_snapshot_without_historical_calls() -> None:
    snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=_candles(10),
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 10, "5m": 2},
        source_version="unit-1m",
    )

    assert snapshot.readiness_state == "READY"
    assert len(snapshot.mtf["1m"]) == 10
    assert len(snapshot.mtf["5m"]) == 2
    assert snapshot.latest_candle_time_by_tf["5m"]
    assert snapshot.scan_time_historical_calls == 0


def test_candle_state_builder_blocks_empty_input_with_exact_mtf_reason_not_no_trade() -> None:
    snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=[],
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 1, "5m": 1},
    )

    assert snapshot.readiness_state == "HARD_BLOCK"
    assert "MTF_TIMEFRAME_MISSING:1m" in snapshot.reason_codes
    assert "MTF_TIMEFRAME_MISSING:5m" in snapshot.reason_codes
    assert "NO_TRADE" not in snapshot.reason_codes
    assert snapshot.scan_time_historical_calls == 0


def test_mtf_state_store_prepared_state_fragment_uses_memory_snapshot() -> None:
    snapshot = CandleStateBuilder().build_mtf_snapshot(symbol="NIFTY", candles_1m=_candles(10), timeframes=("1m", "5m"))
    store = MTFStateStore(freshness_limit_ms=10_000_000_000.0)
    store.publish(snapshot)

    fragment = store.prepared_state_fragment("NIFTY")

    assert fragment["state_versions"]["candles"] == snapshot.snapshot_version
    assert fragment["mtf_readiness"]["status"] == snapshot.readiness_state
    assert fragment["freshness_ages_ms"]["candle_5m_age_ms"] >= 0.0
    assert store.metrics()["scan_time_historical_calls"] == 0



def test_mtf_state_store_hard_blocks_stale_required_timeframes() -> None:
    snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=_candles(10),
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 10, "5m": 2},
        source_version="old-candles",
    )
    store = MTFStateStore(required_timeframes=("1m", "5m"), freshness_limit_ms=1.0)
    published = store.publish(snapshot)
    fragment = store.prepared_state_fragment("NIFTY")

    assert published.readiness_state == "HARD_BLOCK"
    assert any(str(reason).startswith("MTF_REQUIRED_TIMEFRAME_STALE:5m") for reason in published.reason_codes)
    assert "mtf" in fragment["hard_block_layers"]
    assert any(str(reason).startswith("MTF_REQUIRED_TIMEFRAME_STALE:5m") for reason in fragment["reason_codes"])
    assert fragment["runtime_proof_metrics"]["scan_time_historical_calls"] == 0

def test_feature_state_store_builds_features_from_mtf_without_repair_or_fetch() -> None:
    mtf_snapshot = CandleStateBuilder().build_mtf_snapshot(symbol="NIFTY", candles_1m=_candles(10), timeframes=("1m", "5m"))
    store = FeatureStateStore()

    feature_snapshot = store.publish_from_mtf(mtf_snapshot)

    assert feature_snapshot.readiness_state == "READY"
    assert feature_snapshot.features["1m_candle_count"] == 10
    assert feature_snapshot.features["1m_direction"] == "UP"
    assert feature_snapshot.features["5m_candle_count"] == 2
    assert feature_snapshot.scan_time_historical_calls == 0
    fragment = store.prepared_state_fragment("NIFTY")
    assert fragment["state_versions"]["features"] == feature_snapshot.snapshot_version
    assert store.metrics()["scan_time_historical_calls"] == 0


def test_feature_state_store_preserves_mtf_hard_block_reason_codes() -> None:
    mtf_snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=_candles(3),
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 3, "5m": 1},
    )
    feature_snapshot = FeatureStateStore().publish_from_mtf(mtf_snapshot)

    assert mtf_snapshot.readiness_state == "HARD_BLOCK"
    assert feature_snapshot.readiness_state == "HARD_BLOCK"
    assert "MTF_5M_NOT_READY" in feature_snapshot.reason_codes or "FEATURE_STATE_NOT_READY" in feature_snapshot.reason_codes


def test_candle_mtf_feature_state_static_contract_has_no_historical_fetch_dependency() -> None:
    text = Path("optionedge_ai/state_store/candle_feature_state.py").read_text(encoding="utf-8")

    assert "historical_data" not in text
    assert "KiteConnect" not in text
    assert "kite." not in text
    assert "requests." not in text


def test_candle_state_builder_exposes_only_closed_1m_bars_from_quote_updates() -> None:
    from optionedge_ai.state_store.live_data_contracts import InstrumentIdentity, QuoteState

    builder = CandleStateBuilder(builder_lag_limit_ms=10_000_000.0)
    start = datetime(2026, 6, 6, 9, 15)

    def quote(ts, price):
        return QuoteState(
            identity=InstrumentIdentity(instrument_token=900, exchange="NSE", tradingsymbol="NIFTY", instrument="NIFTY"),
            ltp=price,
            bid=price - 1,
            ask=price + 1,
            exchange_timestamp=ts,
            receive_timestamp=ts,
            raw_version=str(price),
        )

    first = builder.on_quote_state_update(quote(start, 100.0))
    assert first is not None
    assert len(first.candles_1m) == 0
    assert first.readiness_state == "HARD_BLOCK"
    assert "CANDLE_1M_NOT_READY" in first.reason_codes

    second = builder.on_quote_state_update(quote(start + timedelta(seconds=30), 101.0))
    assert second is not None
    assert len(second.candles_1m) == 0

    third = builder.on_quote_state_update(quote(start + timedelta(minutes=1), 102.0))
    assert third is not None
    assert len(third.candles_1m) == 1
    closed = dict(third.candles_1m[0])
    assert closed["closed"] is True
    assert closed["close"] == 101.0


def test_candle_state_builder_filters_partial_higher_timeframe_buckets() -> None:
    snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=_candles(3),
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 3, "5m": 1},
        source_version="partial-closed-bars",
    )

    assert snapshot.readiness_state == "HARD_BLOCK"
    assert len(snapshot.mtf["1m"]) == 3
    assert len(snapshot.mtf["5m"]) == 0
    assert "MTF_5M_NOT_READY" in snapshot.reason_codes


def test_mtf_ready_by_tf_false_for_stale_required_timeframes() -> None:
    snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=_candles(10),
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 10, "5m": 2},
        source_version="stale-ready-map",
    )
    store = MTFStateStore(required_timeframes=("1m", "5m"), freshness_limit_ms=1.0)
    published = store.publish(snapshot)
    fragment = store.prepared_state_fragment("NIFTY")
    rows = store.dashboard_truth_rows("NIFTY")

    assert published.readiness_state == "HARD_BLOCK"
    assert fragment["mtf_readiness"]["mtf_ready_by_tf"]["1m"] is False
    assert fragment["mtf_readiness"]["mtf_ready_by_tf"]["5m"] is False
    assert fragment["runtime_proof_metrics"]["mtf_ready_by_tf"]["5m"] is False
    assert rows and rows[0]["mtf_ready_by_tf"]["5m"] is False


def test_feature_state_does_not_publish_fake_oi_or_pcr_values() -> None:
    mtf_snapshot = CandleStateBuilder().build_mtf_snapshot(
        symbol="NIFTY",
        candles_1m=_candles(10),
        timeframes=("1m", "5m"),
        min_candles_by_tf={"1m": 10, "5m": 2},
        source_version="feature-no-fake-oi-pcr",
    )
    feature_snapshot = FeatureStateStore().publish_from_mtf(mtf_snapshot)

    assert feature_snapshot.features["oi_delta"] == "NOT_AVAILABLE_IN_CANDLE_STATE"
    assert feature_snapshot.features["pcr"] == "NOT_AVAILABLE_IN_CANDLE_STATE"
    assert feature_snapshot.features["oi_pcr_source"] == "UNAVAILABLE_REQUIRES_OPTION_CHAIN_OI_STATE"
    assert feature_snapshot.features["oi_delta"] != 0.0


def test_mtf_freshness_is_timeframe_aware_and_does_not_false_block_valid_5m_closed_bar() -> None:
    from optionedge_ai.state_store import MTFStateSnapshot

    now = datetime.now()
    three_minutes_old = (now - timedelta(minutes=3)).isoformat()
    snapshot = MTFStateSnapshot(
        symbol="NIFTY",
        snapshot_version="NIFTY:MTF:TIMEFRAME_AWARE",
        created_at=now.isoformat(),
        created_monotonic=0.0,
        mtf={"5m": ({"date": three_minutes_old, "close": 100.0, "source_count": 5, "closed": True},)},
        readiness_state="READY",
        missing_timeframes=(),
        degraded_timeframes=(),
        reason_codes=("READY",),
        latest_candle_time_by_tf={"5m": three_minutes_old},
        candle_age_ms_by_tf={"5m": 180_000.0},
        builder_lag_ms_by_tf={"5m": 0.0},
        source_versions={"candle_1m": "test"},
        scan_time_historical_calls=0,
    )
    store = MTFStateStore(required_timeframes=("5m",), freshness_limit_ms=1_000.0)
    published = store.publish(snapshot)
    fragment = store.prepared_state_fragment("NIFTY")

    assert published.readiness_state == "READY"
    assert not any(str(reason).startswith("MTF_REQUIRED_TIMEFRAME_STALE:5m") for reason in published.reason_codes)
    assert fragment["runtime_proof_metrics"]["mtf_ready_by_tf"]["5m"] is True
