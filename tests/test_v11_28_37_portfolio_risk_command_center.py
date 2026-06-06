from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionLeg
from optionedge_ai.portfolio import PortfolioRiskMonitor


class Settings:
    def __init__(self, data=None): self.data = data or {}
    def get(self, key, default=None): return self.data.get(key, default)


class Broker:
    def positions(self): return []
    def margins(self): return {"equity":{"available":{"cash":200000},"utilised":{"debits":0}}}


def test_portfolio_risk_allows_clean_defined_risk_spread():
    legs = [
        OptionLeg("NIFTY","2026-06-01",24000,OptionType.CE,TransactionType.BUY,65,price=40,delta=0.45,gamma=0.01,theta=-4,vega=8),
        OptionLeg("NIFTY","2026-06-01",24100,OptionType.CE,TransactionType.SELL,65,price=20,delta=0.35,gamma=0.008,theta=-3,vega=6),
    ]
    snap = PortfolioRiskMonitor(Broker(), Settings({"app.mode":"PAPER","portfolio_risk.max_portfolio_heat_pct":20})).snapshot(legs, "NIFTY", "bull_call_spread")
    assert snap.approved is True
    assert snap.portfolio_heat >= 0
    assert snap.exposure_rows
    assert snap.scenario_rows


def test_portfolio_risk_blocks_high_heat():
    legs = [OptionLeg("BANKNIFTY","2026-06-01",54000,OptionType.CE,TransactionType.SELL,900,price=500,delta=0.5,gamma=0.02,theta=-30,vega=30)]
    snap = PortfolioRiskMonitor(Broker(), Settings({"app.mode":"LIVE","portfolio_risk.max_portfolio_heat_pct":1.0})).snapshot(legs, "BANKNIFTY", "short_call")
    assert snap.approved is False
    assert "Portfolio heat too high" in " | ".join(snap.reasons)


def test_live_broker_unreadable_fails_closed():
    class BadBroker:
        def positions(self): raise RuntimeError("kite down")
    legs = [OptionLeg("NIFTY","2026-06-01",24000,OptionType.CE,TransactionType.BUY,65,price=20)]
    snap = PortfolioRiskMonitor(BadBroker(), Settings({"app.mode":"LIVE","portfolio_risk.block_on_broker_unreadable":True})).snapshot(legs, "NIFTY", "bull_call_spread")
    assert snap.approved is False
    assert "BROKER_PORTFOLIO_TRUTH_UNREADABLE" in " | ".join(snap.reasons)
