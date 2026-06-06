from pathlib import Path

from optionedge_ai.contracts.enums import OptionType, OrderType, TradingMode, TransactionType
from optionedge_ai.contracts.models import EntrySignal, ExecutionPlan, OptionLeg, RiskRewardResult
from optionedge_ai.pricing.position_price_utils import strategy_required_capital
from optionedge_ai.risk.capital.capital_config import CapitalConfig
from optionedge_ai.risk.capital.position_sizer import PositionSizer
from optionedge_ai.risk.capital.paper_wallet_provider import PaperWalletProvider
from optionedge_ai.position_management.models import ManagedPosition, PositionLegState
from optionedge_ai.contracts.models import SCHEMA_VERSION


def _leg(tx, strike, price, qty=50):
    return OptionLeg(
        instrument="NIFTY",
        expiry="2026-05-26",
        strike=strike,
        option_type=OptionType.CE,
        transaction=tx,
        quantity=qty,
        price=price,
        tradingsymbol=f"NIFTY26MAY{int(strike)}CE",
        exchange="NFO",
        lot_size=50,
    )


def _plan(legs):
    return ExecutionPlan(
        mode=TradingMode.PAPER,
        strategy_name="bull_call_spread",
        instrument="NIFTY",
        legs=legs,
        order_type=OrderType.MARKET,
        product="MIS",
        entry=EntrySignal(True, "MARKET", 0, 0, 0, None, "test"),
        risk_reward=RiskRewardResult(0, 0, 1.5, [], 0.5, 1.0, True, "test"),
    )


def test_defined_risk_debit_spread_blocks_net_debit_not_short_margin():
    legs = [_leg(TransactionType.BUY, 24100, 34.20), _leg(TransactionType.SELL, 24150, 18.48)]
    cap = strategy_required_capital(legs, strategy="bull_call_spread", short_option_margin_multiplier=6)
    assert cap["required_capital"] == 786.0
    assert cap["capital_method"] == "DEFINED_RISK_DEBIT_SPREAD_NET_DEBIT"
    estimate = PositionSizer(CapitalConfig(starting_capital=200000)).estimate(_plan(legs), allowed_capital=20000)
    assert estimate.required_capital == 786.0
    assert estimate.max_affordable_lots >= 20


class _Tracker:
    def __init__(self, positions):
        self.positions = positions
    def load_open_positions(self):
        return self.positions


def test_paper_wallet_available_capital_reduces_by_open_spread_block(tmp_path):
    legs = [
        PositionLegState("L1", "NIFTY", "2026-05-26", 24100, "CE", "BUY", 50, 50, 34.20, 34.20, tradingsymbol="B"),
        PositionLegState("L2", "NIFTY", "2026-05-26", 24150, "CE", "SELL", 50, 50, 18.48, 18.48, tradingsymbol="S"),
    ]
    pos = ManagedPosition(SCHEMA_VERSION, "T1", "D1", "S1", "NIFTY", "bull_call_spread", "PAPER", "OPEN", "now", legs, 15.72, None, None, 50, 50)
    cfg = CapitalConfig(starting_capital=200000, paper_wallet_state_path=str(tmp_path / "paper_wallet.json"))
    snap = PaperWalletProvider(cfg, position_tracker=_Tracker([pos])).get_wallet_snapshot()
    assert snap.blocked_capital == 786.0
    assert snap.available_capital == 199214.0
    assert snap.effective_capital == 199214.0


def test_sidebar_collapsed_mode_has_icon_rail_and_flyout_css():
    html = Path("optionedge_ai/realtime_dashboard/html_page.py").read_text(encoding="utf-8")
    assert "professional collapsed sidebar: icon rail" in html
    assert "data-icon=\"⚡\"" in html
    assert "data-title=\"Decision & Risk\"" in html
    assert ".app.sidebarCollapsed .navGroupBtn::before" in html
    assert ".app.sidebarCollapsed .navSection:hover .navItems" in html
    assert "document.querySelector('.navItem[data-page=\"'+p+'\"]')" in html
