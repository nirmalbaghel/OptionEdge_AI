from optionedge_ai.chart_intelligence.chart_intelligence_engine import ChartIntelligenceEngine
from optionedge_ai.contracts.models import OptionChainSnapshot, VolatilitySnapshot
from datetime import datetime

def _candles(n=40):
    out=[]
    price=100.0
    for i in range(n):
        price += 0.4
        out.append({'date':str(i),'open':price-0.2,'high':price+0.6,'low':price-0.4,'close':price+0.3,'volume':1000+i*30})
    out[-1]['close']=out[-2]['high']+1.0
    out[-1]['high']=out[-1]['close']+0.5
    return out

def test_chart_intelligence_detects_mtf_context():
    chain=OptionChainSnapshot(datetime.now(),'NIFTY','NEAREST',100.0,[],50,60,70,65,55,metadata={})
    vol=VolatilitySnapshot(0.15,0.18,55,60,52,1.0,'FAVOR_BUYING')
    engine=ChartIntelligenceEngine({'enabled':True,'require_mtf_confirmation':False})
    snap=engine.analyze('NIFTY', {'5m':_candles(), '15m':_candles(), '1m':_candles()}, chain, vol)
    assert snap.chart_score >= 0
    assert snap.final_direction in {'BULLISH','BEARISH','NEUTRAL'}
    assert isinstance(snap.signals, list)
