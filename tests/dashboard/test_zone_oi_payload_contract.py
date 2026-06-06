from optionedge_ai.realtime_dashboard.zone_oi_flow_intelligence import build_zone_oi_flow_intelligence
from optionedge_ai.realtime_dashboard.page_registry import get_page_definition
from optionedge_ai.realtime_dashboard.page_api import get_dashboard_page_api_definition
from optionedge_ai.realtime_dashboard.page_renderers.zone_oi_flow_page import render_zone_oi_flow_page
from tests.intelligence.test_supply_demand_zone_engine import _candles
from tests.intelligence.test_oi_flow_state_engine import _snapshots


def test_zone_oi_dashboard_payload_contract_and_page_registry():
    payload=build_zone_oi_flow_intelligence(selected_symbol='NIFTY', candle_rows=_candles(), option_rows=_snapshots())
    assert payload['selected_symbol']=='NIFTY'
    assert payload['summary']
    assert 'zone_rows' in payload and 'oi_flow_rows' in payload and 'confluence_rows' in payload
    assert payload['safety_contract']['broker_kite_call'] is False
    assert payload['safety_contract']['fake_data_generation'] is False
    page=get_page_definition('zoneoiflow')
    assert page and page.data_contract_key=='zone_oi_flow_intelligence'
    assert get_dashboard_page_api_definition('zoneoiflow') is not None
    html=render_zone_oi_flow_page()
    assert 'Zone + OI Flow Intelligence' in html
    assert 'zoneOiFlowZones' in html


def test_zone_oi_payload_missing_data_shows_insufficient_not_dummy():
    payload=build_zone_oi_flow_intelligence(selected_symbol='BANKNIFTY', candle_rows=[], option_rows=[])
    assert payload['summary'][0]['data_quality']=='INSUFFICIENT'
    assert payload['zone_rows']==[]
    assert payload['oi_flow_rows']==[]
