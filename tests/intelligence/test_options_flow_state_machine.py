from optionedge_ai.intelligence.oi_flow import OIFlowStateEngine


def rows(case):
    out=[]
    cases={
        'long': [(1000,1000,100,100,22000),(1150,1300,104,96,22060)],
        'short': [(1000,1000,100,100,22000),(1300,1150,96,104,21940)],
        'short_cover': [(1200,1000,100,100,22000),(900,1050,106,98,22070)],
        'long_unwind': [(1000,1200,100,100,22000),(1050,850,98,106,21920)],
        'conflict': [(1000,1000,100,100,22000),(1300,1300,96,96,22005)],
    }
    for t, vals in zip(['09:30','09:31'], cases[case]):
        ce_oi, pe_oi, ce_ltp, pe_ltp, spot=vals
        for strike in [21900,22000,22100]:
            out.append({'timestamp':t,'instrument':'NIFTY','strike':strike,'option_type':'CE','ltp':ce_ltp,'oi':ce_oi,'volume':500,'iv':12,'underlying':spot,'bid':ce_ltp-1,'ask':ce_ltp+1})
            out.append({'timestamp':t,'instrument':'NIFTY','strike':strike,'option_type':'PE','ltp':pe_ltp,'oi':pe_oi,'volume':500,'iv':12,'underlying':spot,'bid':pe_ltp-1,'ask':pe_ltp+1})
    return out


def test_long_and_short_build_up():
    assert OIFlowStateEngine().analyze(rows('long'), symbol='NIFTY', spot=22060).buildup_state == 'LONG_BUILDUP'
    assert OIFlowStateEngine().analyze(rows('short'), symbol='NIFTY', spot=21940).buildup_state == 'SHORT_BUILDUP'


def test_covering_and_unwinding_warning():
    sc = OIFlowStateEngine().analyze(rows('short_cover'), symbol='NIFTY', spot=22070)
    lu = OIFlowStateEngine().analyze(rows('long_unwind'), symbol='NIFTY', spot=21920)
    assert sc.buildup_state == 'SHORT_COVERING'
    assert sc.covering_only_warning == 'YES'
    assert sc.call_short_covering == 'ACTIVE'
    assert lu.buildup_state == 'LONG_UNWINDING'
    assert lu.covering_only_warning == 'YES'
    assert lu.put_short_covering == 'ACTIVE'


def test_call_put_writing_unwinding_and_conflict():
    r = OIFlowStateEngine().analyze(rows('conflict'), symbol='NIFTY', spot=22005)
    assert r.call_writing_strength > 0
    assert r.put_writing_strength > 0
    assert r.oi_signal_conflict in {'CONFLICT','NONE'}
    assert r.state_rows


def test_stale_missing_oi_is_insufficient():
    r = OIFlowStateEngine().analyze([{'timestamp':'09:30','instrument':'NIFTY','strike':22000,'option_type':'CE','ltp':100,'oi':1000}], symbol='NIFTY')
    assert r.status == 'INSUFFICIENT_DATA'
    assert r.decision_impact == 'INSUFFICIENT'
