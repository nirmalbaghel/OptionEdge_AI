from __future__ import annotations

from datetime import date
from pathlib import Path

from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider


class Settings:
    def __init__(self):
        self.values = {
            "option_chain.strikes_around_atm": 1,
            "option_chain.max_strikes_around_atm": 8,
            "option_chain.min_rows": 1,
            "runtime.print_live_snapshot_stage_progress": False,
            "performance.console_stage_trace_enabled": False,
            "runtime.enforce_kite_quote_timeout": False,
        }

    def get(self, key, default=None):
        return self.values.get(key, default)


class FakeKite:
    def __init__(self):
        self.calls = 0

    def quote(self, symbols):
        self.calls += 1
        out = {}
        for idx, sym in enumerate(symbols):
            side_offset = 1 if sym.endswith("CE") else 2
            base = 100 + self.calls + side_offset + idx
            out[sym] = {
                "last_price": base,
                "volume": 1000 + self.calls,
                "oi": 5000 + self.calls,
                "timestamp": "2026-06-02T10:00:00",
                "instrument_token": 100000 + idx,
                "depth": {
                    "buy": [{"price": base - 0.5, "quantity": 100}],
                    "sell": [{"price": base + 0.5, "quantity": 100}],
                },
            }
        return out


class FakeKiteMissingDepth:
    def quote(self, symbols):
        return {
            sym: {
                "last_price": 123.45,
                "volume": 100,
                "oi": 1000,
                "timestamp": "2026-06-02T10:00:00",
                "depth": {"buy": [], "sell": []},
            }
            for sym in symbols
        }


class FreshQuoteKite:
    def __init__(self):
        self.calls = 0

    def quote(self, symbols):
        self.calls += 1
        out = {}
        for idx, sym in enumerate(symbols):
            if sym.startswith("NSE:"):
                out[sym] = {
                    "last_price": 24000.0,
                    "ohlc": {"open": 23950, "high": 24050, "low": 23900},
                    "instrument_token": 256265,
                }
                continue
            side_offset = 1 if sym.endswith("CE") else 2
            base = 100 + side_offset + idx
            out[sym] = {
                "last_price": base,
                "volume": 1000,
                "oi": 5000,
                "instrument_token": 100000 + idx,
                "depth": {
                    "buy": [{"price": base - 0.5, "quantity": 100}],
                    "sell": [{"price": base + 0.5, "quantity": 100}],
                },
            }
        return out


class Master:
    def __init__(self, records):
        self.records = records


class Broker:
    def __init__(self, kite, records):
        self._kite = kite
        self.instrument_master = Master(records)


def _instruments(expiry="2026-06-04"):
    rows = []
    token = 1
    for strike in [23950, 24000, 24050]:
        for side in ["CE", "PE"]:
            rows.append(
                {
                    "name": "NIFTY",
                    "tradingsymbol": f"NIFTY26JUN{int(strike)}{side}",
                    "expiry": expiry,
                    "exchange": "NFO",
                    "instrument_type": side,
                    "strike": strike,
                    "instrument_token": token,
                    "lot_size": 50,
                }
            )
            token += 1
    return rows


def test_static_template_cache_hits_after_first_build_and_live_overlay_stays_fresh():
    provider = LiveSnapshotProvider(Settings())
    kite = FakeKite()
    timings_1 = {}
    rows_1 = provider._build_rows_from_master_and_quote(kite, _instruments(), "NIFTY", "2026-06-04", 24000.0, timings_1)
    assert rows_1
    assert timings_1["snapshot_provider.raw_option_rows_cache_hit"] == 0.0
    assert timings_1["snapshot_provider.raw_option_rows_cache_miss_reason"] == "CACHE_EMPTY"
    assert "snapshot_provider.static_template_cache_ms" in timings_1
    assert "snapshot_provider.live_overlay_ms" in timings_1
    assert "snapshot_provider.quote_parse_ms" in timings_1

    timings_2 = {}
    rows_2 = provider._build_rows_from_master_and_quote(kite, _instruments(), "NIFTY", "2026-06-04", 24001.5, timings_2)
    assert timings_2["snapshot_provider.raw_option_rows_cache_hit"] == 1.0
    # The static metadata is cached, but live quotes are still fetched again and values change.
    assert kite.calls == 2
    assert rows_2[0]["ce_ltp"] != rows_1[0]["ce_ltp"]


def test_static_template_cache_invalidates_on_expiry_and_config_change():
    settings = Settings()
    provider = LiveSnapshotProvider(settings)
    kite = FakeKite()

    first = {}
    provider._build_rows_from_master_and_quote(kite, _instruments("2026-06-04"), "NIFTY", "2026-06-04", 24000.0, first)
    assert first["snapshot_provider.raw_option_rows_cache_hit"] == 0.0

    second = {}
    provider._build_rows_from_master_and_quote(kite, _instruments("2026-06-11"), "NIFTY", "2026-06-11", 24000.0, second)
    assert second["snapshot_provider.raw_option_rows_cache_hit"] == 0.0
    assert second["snapshot_provider.raw_option_rows_cache_invalidation_reason"] == "EXPIRY_CHANGED"

    third = {}
    settings.values["option_chain.strikes_around_atm"] = 2
    provider._build_rows_from_master_and_quote(kite, _instruments("2026-06-11"), "NIFTY", "2026-06-11", 24000.0, third)
    assert third["snapshot_provider.raw_option_rows_cache_hit"] == 0.0
    assert third["snapshot_provider.raw_option_rows_cache_invalidation_reason"] in {"STRIKE_CONFIG_CHANGED", "CONFIG_CHANGED"}


def test_live_overlay_does_not_use_ltp_as_fake_bid_ask_when_depth_missing():
    provider = LiveSnapshotProvider(Settings())
    rows = provider._build_rows_from_master_and_quote(
        FakeKiteMissingDepth(), _instruments(), "NIFTY", "2026-06-04", 24000.0, {}
    )
    assert rows
    assert rows[0]["ce_ltp"] == 123.45
    assert rows[0]["ce_bid"] == 0.0
    assert rows[0]["ce_ask"] == 0.0
    assert rows[0]["ce_bid"] != rows[0]["ce_ltp"]
    assert rows[0]["ce_ask"] != rows[0]["ce_ltp"]


def test_phase1_required_snapshot_metric_aliases_are_emitted():
    provider = LiveSnapshotProvider(Settings())
    instruments = _instruments()
    timings = {}
    provider._get_option_static_template(instruments, "NIFTY", "2026-06-04", 2)
    rows = provider._build_rows_from_master_and_quote(FakeKite(), instruments, "NIFTY", "2026-06-04", 24000.0, timings=timings)
    assert rows
    assert "snapshot_provider.raw_option_rows_template_build_ms" in timings
    assert "snapshot_provider.static_template_build_ms" in timings
    assert "snapshot_provider.raw_option_rows_template_cache_hit" in timings
    assert "snapshot_provider.live_overlay_ms" in timings
    assert "snapshot_provider.raw_option_rows_count" in timings


def test_fresh_selected_quote_age_seconds_does_not_trigger_retry_hot_path():
    settings = Settings()
    settings.values["quote_truth.retry_selected_stale_quotes"] = True
    settings.values["quote_truth.selected_leg_max_age_seconds"] = 5
    settings.values["quote_truth.stale_quote_retry_timeout_ms"] = 700
    kite = FreshQuoteKite()
    timings = {}
    rows = LiveSnapshotProvider(settings)._build_rows_from_master_and_quote(
        kite,
        _instruments(),
        "NIFTY",
        "2026-06-04",
        24000.0,
        timings=timings,
    )
    assert rows
    assert kite.calls == 1
    assert timings["snapshot_provider.selected_stale_quote_retry_count"] == 0.0
    assert "selected_stale_quote_retry_0_ms" not in timings
    assert rows[0]["ce_quote_age_seconds"] <= 5
    assert rows[0]["ce_quote_freshness"] == rows[0]["ce_quote_age_seconds"]


def test_short_ttl_snapshot_cache_returns_warm_bundle_without_broker_refetch():
    settings = Settings()
    settings.values["performance.live_snapshot_short_ttl_cache_enabled"] = True
    settings.values["performance.live_snapshot_cache_ttl_ms"] = 900
    settings.values["data.source"] = "KITE"
    settings.values["risk.stale_feed_seconds"] = 5
    kite = FreshQuoteKite()
    provider = LiveSnapshotProvider(settings, Broker(kite, _instruments()))

    first = provider.get_snapshot("NIFTY")
    second = provider.get_snapshot("NIFTY")

    assert first.data_quality.approved
    assert second.data_quality.approved
    assert kite.calls == 2  # first scan: index quote + option quote; second scan: cache hit
    timings = second.data_quality.stage_timings_ms
    assert timings["snapshot_provider.live_snapshot_cache_hit"] == 1.0
    assert timings["snapshot_provider.live_snapshot_total_ms"] == 0.0
    assert second.market.metadata["live_snapshot_cache_hit"] is True


def test_post_decision_truth_attach_is_not_profiled_as_trading_core_stage():
    text = Path("optionedge_ai/orchestration/decision_pipeline.py").read_text(encoding="utf-8")
    assert 'with profiler.stage("post_decision_logging_enqueue")' not in text
    assert "SIDE_EFFECT_NON_BLOCKING_NOT_TRADING_CORE" in text
