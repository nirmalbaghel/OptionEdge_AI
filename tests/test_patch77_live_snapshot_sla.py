from datetime import datetime, date, timedelta
from pathlib import Path
import time
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from optionedge_ai.config.settings import Settings
from optionedge_ai.data.live_snapshot_provider import LiveSnapshotProvider
from optionedge_ai.notifications.notification_router import NotificationRouter
from optionedge_ai.alerts.alert_manager import AlertManager

class Master:
    def __init__(self, records): self.records = records

class FakeKite:
    def __init__(self, delay=0.0, missing=None):
        self.delay=delay; self.missing=set(missing or [])
    def quote(self, symbols):
        if self.delay: time.sleep(self.delay)
        out={}
        now=datetime.now()
        for sym in symbols:
            if sym in self.missing: continue
            if sym.startswith('NSE:'):
                out[sym]={"last_price":23879.60,"ohlc":{"open":23900,"high":24000,"low":23800},"instrument_token":256265}
            else:
                strike=float(''.join(ch for ch in sym if ch.isdigit())[-5:] or 23800)
                out[sym]={
                  "last_price":100.0, "volume":1000, "oi":10000,
                  "depth":{"buy":[{"price":99.5,"quantity":500}], "sell":[{"price":100.5,"quantity":500}]},
                  "instrument_token":hash(sym)%10000000,
                  "last_trade_time": now-timedelta(minutes=30),
                }
        return out

class Broker:
    def __init__(self,kite,records): self._kite=kite; self.instrument_master=Master(records)

def make_records():
    exp=date.today()+timedelta(days=1)
    records=[]
    for strike in range(23650,24051,50):
        for opt in ('CE','PE'):
            records.append({"tradingsymbol":f"NIFTY{exp.strftime('%y%m%d')}{strike}{opt}","name":"NIFTY","expiry":exp,"strike":float(strike),"exchange":"NFO","instrument_type":opt,"lot_size":50,"instrument_token":strike+(1 if opt=='CE' else 2)})
    return records

def settings():
    return Settings({
      "data":{"source":"KITE","skip_mtf_when_data_unsafe":True,"allow_last_trade_time_as_quote_timestamp":False},
      "risk":{"stale_feed_seconds":5},
      "option_chain":{"strike_window":4,"min_rows":8},
      "greeks":{"risk_free_rate":0.06,"fallback_iv":0.18},
      "quant_scenario":{"allow_config_fallback_iv": True},
      "chart_intelligence":{"min_candles":20,"lookback_days":1},
      "notifications":{"enabled":True,"global_min_severity":"WARNING","console":{"enabled":False},"telegram":{"enabled":True,"bot_token":"x","chat_id":"y","timeout_seconds":2,"async_delivery_enabled":True},"alert_logger":{"enabled":False},"rate_limits":{"max_per_minute":100,"suppress_duplicate_seconds":0}},
    })

# Test 1: old last_trade_time but fresh REST received_at must pass freshness.
provider=LiveSnapshotProvider(settings(), Broker(FakeKite(), make_records()))
bundle=provider.get_snapshot('NIFTY')
assert bundle.data_quality.stage_timings_ms, 'stage timings missing'
assert bundle.data_quality.feed_age_seconds < 5, bundle.data_quality.fatal
assert not bundle.data_quality.diagnostics.get('stale_quote_rows'), bundle.data_quality.diagnostics

# Test 2: missing option quotes must be diagnosed, not silently marked fresh.
missing=[]
for r in [x for x in make_records() if x['strike'] in (23850.0, 23900.0)][:2]: missing.append('NFO:'+r['tradingsymbol'])
provider2=LiveSnapshotProvider(settings(), Broker(FakeKite(missing=missing), make_records()))
bundle2=provider2.get_snapshot('NIFTY')
diag=bundle2.data_quality.diagnostics.get('stale_quote_rows') or []
assert diag, 'missing quote diagnostics absent'
assert any(d.get('quote_missing') for d in diag), diag

# Test 3: Telegram warning alert must not block scan path when async enabled.
r=NotificationRouter(settings())
am=AlertManager(r)
t0=time.perf_counter()
am.emit('WARNING','TRADE_DECISION_NO_TRADE','No trade data unsafe', metadata={'instrument':'NIFTY'})
elapsed=time.perf_counter()-t0
assert elapsed < 0.5, elapsed

print({'passed':3,'bundle_feed_age':bundle.data_quality.feed_age_seconds,'diag_count':len(diag),'alert_elapsed':round(elapsed,4)})
