from optionedge_ai.intelligence.oi_flow import OIFlowStateEngine


def _snapshots():
    rows=[]
    for t, ce_oi, pe_oi, ce_ltp, pe_ltp, spot in [
        ('09:30',1000,1200,100,90,22000),
        ('09:31',1120,1370,103,86,22060),
    ]:
        for strike in [21900,22000,22100]:
            rows.append({'timestamp':t,'instrument':'NIFTY','strike':strike,'option_type':'CE','ltp':ce_ltp+(strike-22000)/100,'oi':ce_oi,'volume':400,'iv':12,'underlying':spot,'bid':99,'ask':101})
            rows.append({'timestamp':t,'instrument':'NIFTY','strike':strike,'option_type':'PE','ltp':pe_ltp-(strike-22000)/100,'oi':pe_oi,'volume':450,'iv':12,'underlying':spot,'bid':89,'ask':91})
    return rows


def test_oi_flow_state_engine_classifies_buildup_and_writing_side_specific():
    res=OIFlowStateEngine().analyze(_snapshots(), symbol='NIFTY', spot=22060)
    assert res.status == 'OK'
    assert res.buildup_state in {'LONG_BUILDUP','NEUTRAL'}
    assert res.put_writing_strength > 0
    assert res.call_writing_strength >= 0
    assert res.oi_data_quality == 'OK'
    assert res.state_rows


def test_oi_flow_state_engine_missing_snapshots_is_insufficient():
    res=OIFlowStateEngine().analyze([], symbol='NIFTY')
    assert res.status == 'INSUFFICIENT_DATA'
    assert res.oi_data_quality == 'INSUFFICIENT'
    assert res.decision_impact == 'INSUFFICIENT'
