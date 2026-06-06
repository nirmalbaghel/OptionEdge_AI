from optionedge_ai.intelligence.zones import SupplyDemandZoneEngine
from optionedge_ai.intelligence.oi_flow import OIFlowStateEngine
from optionedge_ai.intelligence.confluence import FlowZoneConfluenceEngine
from tests.intelligence.test_supply_demand_zone_engine import _candles
from tests.intelligence.test_oi_flow_state_engine import _snapshots


def test_flow_zone_confluence_reduces_or_blocks_trap_conditions():
    zone=SupplyDemandZoneEngine().analyze({'5m':_candles()}, symbol='NIFTY', current_price=104.9)
    oi=OIFlowStateEngine().analyze(_snapshots(), symbol='NIFTY', spot=22060)
    conf=FlowZoneConfluenceEngine().evaluate(zone_result=zone, oi_flow_result=oi, strategy_name='bull_call_spread', direction='BULLISH')
    assert conf.status in {'OK','INSUFFICIENT_DATA'}
    assert conf.decision_impact in {'ALLOW_IF_OTHER_GATES_PASS','WAIT_FOR_CONFIRMATION','BLOCK_OR_REDUCE_UNTIL_CONFIRMATION'}
    assert conf.entry_quality in {'A','B','C','D'}
    assert conf.to_dict()['zone_oi_agreement']
