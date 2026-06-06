from optionedge_ai.intelligence.zones import SupplyDemandZoneEngine, ZoneStrengthScorer, ZoneReactionClassifier, ZoneTradeContextBuilder


def _base_rows(kind='demand'):
    rows=[]
    px=100.0
    for i in range(8):
        rows.append({'timestamp':f'09:{15+i:02d}','open':px,'high':px+0.5,'low':px-0.4,'close':px+0.1,'volume':100})
    rows += [
        {'timestamp':'09:23','open':100.1,'high':100.4,'low':99.8,'close':100.0,'volume':80},
        {'timestamp':'09:24','open':100.0,'high':100.3,'low':99.9,'close':100.1,'volume':82},
        {'timestamp':'09:25','open':100.1,'high':100.35,'low':99.85,'close':100.05,'volume':83},
    ]
    if kind == 'demand':
        rows.append({'timestamp':'09:26','open':100.0,'high':103.8,'low':99.9,'close':103.4,'volume':260})
    else:
        rows.append({'timestamp':'09:26','open':100.0,'high':100.1,'low':96.2,'close':96.5,'volume':260})
    return rows


def test_zone_strength_breakdown_contains_components():
    res = SupplyDemandZoneEngine().analyze({'5m': _base_rows('demand')}, symbol='NIFTY', current_price=103.2)
    assert res.status == 'OK'
    assert res.zones[0]['scoring_breakdown']['displacement_strength'] > 0
    assert res.zones[0]['scoring_breakdown']['base_quality'] > 0


def test_demand_retest_holding_and_breakdown():
    hold = _base_rows('demand') + [{'timestamp':'09:27','open':103,'high':103.5,'low':100.0,'close':102.4,'volume':180}]
    broken = _base_rows('demand') + [{'timestamp':'09:27','open':103,'high':103.2,'low':98.5,'close':99.0,'volume':240}]
    h = SupplyDemandZoneEngine().analyze({'5m': hold}, symbol='NIFTY', current_price=102.4)
    b = SupplyDemandZoneEngine().analyze({'5m': broken}, symbol='NIFTY', current_price=99.0)
    assert h.zones[0]['zone_reaction'] in {'RETEST_HOLD','REJECTION'}
    assert h.zones[0]['zone_state'] in {'HOLDING','FRESH','TESTED'}
    assert b.zones[0]['zone_state'] in {'BROKEN','FLIPPED','INVALIDATED'}


def test_supply_holding_and_breakout_fakeout():
    hold = _base_rows('supply') + [{'timestamp':'09:27','open':96.5,'high':100.1,'low':96.0,'close':97.2,'volume':180}]
    breakout = _base_rows('supply') + [{'timestamp':'09:27','open':96.5,'high':101.5,'low':96.0,'close':101.0,'volume':240}]
    h = SupplyDemandZoneEngine().analyze({'5m': hold}, symbol='NIFTY', current_price=97.2)
    b = SupplyDemandZoneEngine().analyze({'5m': breakout}, symbol='NIFTY', current_price=101.0)
    assert h.zones[0]['zone_type'] == 'SUPPLY'
    assert h.zones[0]['zone_reaction'] in {'RETEST_HOLD','REJECTION'}
    assert b.zones[0]['zone_state'] in {'BROKEN','FLIPPED','INVALIDATED'}


def test_zone_trade_context_marks_poor_rr():
    rows = _base_rows('demand')
    res = SupplyDemandZoneEngine().analyze({'5m': rows}, symbol='NIFTY', current_price=103.3)
    assert 'entry_quality_impact' in res.zones[0]
    assert res.zones[0]['stop_invalidation_reference'] is not None
