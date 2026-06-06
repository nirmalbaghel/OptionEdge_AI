from optionedge_ai.intelligence.zone_oi_flow_intelligence import ZoneOIFlowIntelligenceEngine


def candles():
    rows=[]
    for i in range(8): rows.append({'timestamp':f'09:{15+i:02d}','open':100,'high':100.5,'low':99.7,'close':100.1,'volume':100})
    rows += [
        {'timestamp':'09:23','open':100,'high':100.3,'low':99.8,'close':100.1,'volume':80},
        {'timestamp':'09:24','open':100.1,'high':100.4,'low':99.9,'close':100,'volume':80},
        {'timestamp':'09:25','open':100,'high':103.5,'low':99.9,'close':103.0,'volume':300},
    ]
    return {'5m': rows}


def chain(put_write=True):
    out=[]
    for t, peoi, peltp in [('09:30',1000,100),('09:31',1400,95 if put_write else 105)]:
        for strike in [100,101,102,103]:
            out.append({'timestamp':t,'instrument':'NIFTY','strike':strike,'option_type':'PE','ltp':peltp,'oi':peoi,'volume':400,'underlying':103,'bid':peltp-1,'ask':peltp+1})
            out.append({'timestamp':t,'instrument':'NIFTY','strike':strike,'option_type':'CE','ltp':100,'oi':1000,'volume':400,'underlying':103,'bid':99,'ask':101})
    return out


def test_common_decision_path_consumes_zone_oi_metrics():
    chk = ZoneOIFlowIntelligenceEngine().evaluate(instrument='NIFTY', strategy_name='bull_call_spread', mtf_candles=candles(), chain=chain(), prediction={'market_move_bias':'BULLISH'})
    assert chk.name == 'zone_oi_flow_intelligence'
    assert 'zone_intelligence' in chk.metrics
    assert 'oi_flow_intelligence' in chk.metrics
    assert chk.metrics['paper_live_common_path'] is True
    assert chk.metrics['broker_kite_call'] is False


def test_missing_data_reduces_trust_not_fake_confidence():
    chk = ZoneOIFlowIntelligenceEngine().evaluate(instrument='NIFTY', mtf_candles={}, chain=[], prediction={})
    assert chk.metrics['data_quality'] == 'INSUFFICIENT'
    assert chk.score <= 52
    assert chk.action in {'WATCH','ALLOW'}
