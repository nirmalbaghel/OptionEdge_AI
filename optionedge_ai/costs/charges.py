from __future__ import annotations

from dataclasses import dataclass
from optionedge_ai.contracts.enums import TransactionType
from optionedge_ai.contracts.models import OptionLeg


@dataclass(frozen=True)
class ChargesBreakdown:
    brokerage: float
    stt: float
    exchange_txn: float
    sebi: float
    gst: float
    stamp: float
    total: float


class IndianOptionsChargesModel:
    """Approximate configurable Indian options cost model.

    Defaults are intentionally conservative and should be calibrated with the
    broker's official calculator before live deployment.
    """

    def __init__(
        self,
        brokerage_per_order: float = 20.0,
        exchange_txn_pct: float = 0.00053,
        sebi_pct: float = 0.000001,
        gst_pct: float = 0.18,
        stt_sell_pct: float = 0.000625,
        stamp_buy_pct: float = 0.00003,
    ) -> None:
        self.brokerage_per_order = brokerage_per_order
        self.exchange_txn_pct = exchange_txn_pct
        self.sebi_pct = sebi_pct
        self.gst_pct = gst_pct
        self.stt_sell_pct = stt_sell_pct
        self.stamp_buy_pct = stamp_buy_pct

    def estimate_entry_exit(self, legs: list[OptionLeg]) -> ChargesBreakdown:
        turnover = sum(abs((leg.price or 0.0) * leg.quantity) for leg in legs) * 2.0
        orders = max(1, len(legs) * 2)
        brokerage = self.brokerage_per_order * orders
        exchange = turnover * self.exchange_txn_pct
        sebi = turnover * self.sebi_pct
        sell_turnover = sum(abs((l.price or 0.0) * l.quantity) for l in legs if l.transaction == TransactionType.SELL) * 2.0
        buy_turnover = sum(abs((l.price or 0.0) * l.quantity) for l in legs if l.transaction == TransactionType.BUY)
        stt = sell_turnover * self.stt_sell_pct
        stamp = buy_turnover * self.stamp_buy_pct
        gst = (brokerage + exchange) * self.gst_pct
        total = brokerage + exchange + sebi + stt + stamp + gst
        return ChargesBreakdown(round(brokerage, 2), round(stt, 2), round(exchange, 2), round(sebi, 2), round(gst, 2), round(stamp, 2), round(total, 2))
