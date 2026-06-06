from optionedge_ai.intelligence.zones import SupplyDemandZoneEngine


def _candles():
    rows=[]
    base=100.0
    for i in range(10):
        rows.append({'timestamp':f'09:{15+i:02d}','open':base+i*0.1,'high':base+0.8+i*0.1,'low':base-0.5+i*0.1,'close':base+0.2+i*0.1,'volume':100})
    rows += [
        {'timestamp':'09:25','open':101,'high':101.3,'low':100.8,'close':101.1,'volume':90},
        {'timestamp':'09:26','open':101.05,'high':101.35,'low':100.85,'close':101.0,'volume':92},
        {'timestamp':'09:27','open':101.0,'high':104.8,'low':100.9,'close':104.4,'volume':250},
        {'timestamp':'09:28','open':104.5,'high':105.5,'low':103.9,'close':105.0,'volume':170},
        {'timestamp':'09:29','open':105.0,'high':105.8,'low':104.4,'close':105.2,'volume':160},
    ]
    return rows


def test_supply_demand_zone_engine_detects_non_repainting_demand_zone():
    res=SupplyDemandZoneEngine().analyze({'5m':_candles()}, symbol='NIFTY', current_price=104.9)
    assert res.status == 'OK'
    assert res.nearest_demand_zone
    assert res.nearest_demand_zone['zone_type'] == 'DEMAND'
    assert res.nearest_demand_zone['no_lookahead_source_time'] <= '09:27'
    assert res.zone_invalidation is not None
    assert res.zone_decision_impact in {'SUPPORT_BULLISH','REDUCE_CONFIDENCE'}


def test_supply_demand_zone_engine_missing_data_is_insufficient_not_fake():
    res=SupplyDemandZoneEngine().analyze({'5m':[]}, symbol='NIFTY')
    assert res.status == 'INSUFFICIENT_DATA'
    assert res.zones == []
    assert res.data_quality == 'INSUFFICIENT'
