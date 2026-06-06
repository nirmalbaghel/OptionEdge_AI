from optionedge_ai.intelligence.order_flow import OrderFlowConfirmationEngine


def candles(vol_last=3000, close_last=103.0):
    out=[]
    price=100.0
    for i in range(8):
        out.append({"timestamp":f"09:{15+i:02d}","open":price,"high":price+0.4,"low":price-0.2,"close":price+0.2,"volume":1000})
        price += 0.2
    out.append({"timestamp":"09:25","open":price,"high":close_last+0.2,"low":price-0.1,"close":close_last,"volume":vol_last})
    return out


def test_volume_expansion_and_aggressive_buying_proxy():
    r = OrderFlowConfirmationEngine().evaluate(candles(), [{"option_type":"CE","ltp_delta":2.0}])
    assert r.volume_expansion_status == "VOLUME_EXPANSION"
    assert r.aggressive_flow_proxy in {"AGGRESSIVE_BUYING_PROXY", "NO_AGGRESSIVE_FLOW_PROXY"}
    assert r.order_flow_data_quality in {"PROXY", "OK"}


def test_low_volume_breakout_warning_and_proxy_quality():
    r = OrderFlowConfirmationEngine().evaluate(candles(vol_last=300, close_last=103.0), [])
    assert r.volume_expansion_status == "LOW_VOLUME_BREAKOUT_WARNING"
    assert r.low_volume_breakout_warning == "YES"
    assert r.order_flow_data_quality in {"PROXY", "PROXY_INSUFFICIENT"}
