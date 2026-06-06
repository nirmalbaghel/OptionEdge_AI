from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import ZoneOIFlowDashboardBuilder


def _candle(ts: str, close: float) -> dict:
    return {"timestamp": ts, "timeframe": "5m", "open": close - 1, "high": close + 1, "low": close - 2, "close": close, "volume": 1000}


def test_zone_oi_replay_uses_incremental_prefix_rows(monkeypatch):
    builder = ZoneOIFlowDashboardBuilder()
    seen = []

    original = builder._replay_state_at

    def spy(*, symbol, candles, options, context, decisions, exits):
        seen.append((len(candles), len(options), len(context), len(decisions), len(exits)))
        return original(symbol=symbol, candles=candles, options=options, context=context, decisions=decisions, exits=exits)

    monkeypatch.setattr(builder, "_replay_state_at", spy)
    payload = builder.build(
        selected_symbol="NIFTY",
        candle_rows=[
            _candle("2026-05-29T09:15:00", 23000),
            _candle("2026-05-29T09:20:00", 23005),
            _candle("2026-05-29T09:25:00", 23010),
        ],
        option_rows=[
            {"timestamp": "2026-05-29T09:20:00", "instrument": "NIFTY", "underlying": 23005, "oi": 1000, "oi_change": 50, "option_type": "CE", "strike": 23000},
            {"timestamp": "2026-05-29T09:25:00", "instrument": "NIFTY", "underlying": 23010, "oi": 1100, "oi_change": 100, "option_type": "CE", "strike": 23000},
        ],
        context_rows=[
            {"timestamp": "2026-05-29T09:20:00", "instrument": "NIFTY", "vwap": 23000, "cpr_width": 0.3},
            {"timestamp": "2026-05-29T09:25:00", "instrument": "NIFTY", "vwap": 23002, "cpr_width": 0.3},
        ],
        decision_rows=[
            {"timestamp": "2026-05-29T09:25:00", "instrument": "NIFTY", "selected_strategy": "bull_call_spread"},
        ],
        exit_rows=[],
    )

    assert len(payload.replay_rows) == 3
    assert [row[0] for row in seen] == [1, 2, 3]
    assert [row[1] for row in seen] == [0, 1, 2]
    assert [row[2] for row in seen] == [0, 1, 2]
    assert [row[3] for row in seen] == [0, 0, 1]
    assert all(row["candle_time"] == row["no_lookahead_source_time"] for row in payload.replay_rows)
