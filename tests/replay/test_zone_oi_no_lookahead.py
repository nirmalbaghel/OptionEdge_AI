from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence
from tests.intelligence.test_supply_demand_zone_engine import _candles
from tests.intelligence.test_oi_flow_state_engine import _snapshots


def test_zone_oi_replay_rows_use_candle_time_as_no_lookahead_source_time():
    payload=build_zone_oi_flow_intelligence(selected_symbol='NIFTY', candle_rows=_candles(), option_rows=_snapshots())
    assert payload['replay_rows']
    for row in payload['replay_rows']:
        assert row['no_lookahead_source_time'] == row['candle_time']
        assert 'zone_state_at_candle' in row
        assert 'oi_state_at_candle' in row
