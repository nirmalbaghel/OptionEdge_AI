from __future__ import annotations
from dataclasses import dataclass
from typing import List, Optional
from optionedge_ai.contracts.models import OptionLeg
from .instrument_master import KiteInstrumentMaster, InstrumentRecord

@dataclass
class ResolveResult:
    resolved_legs: List[OptionLeg]
    approved: bool
    reasons: List[str]

class TradingsymbolResolver:
    """Converts symbolic option legs into exact Zerodha tradingsymbols.

    It never guesses. If expiry/strike/type cannot be matched in instrument
    master, order flow must stop before reaching the broker.
    """
    def __init__(self, master: KiteInstrumentMaster, exchange: str = "NFO"):
        self.master = master
        self.exchange = exchange

    def resolve_legs(self, legs: List[OptionLeg]) -> ResolveResult:
        resolved: List[OptionLeg] = []
        reasons: List[str] = []
        for leg in legs:
            if leg.tradingsymbol:
                rec = self.master.get_by_symbol(leg.tradingsymbol, leg.exchange)
                if not rec:
                    reasons.append(f"Broker symbol not found in master: {leg.exchange}:{leg.tradingsymbol}")
                    continue
                resolved.append(leg.with_broker_symbol(rec.tradingsymbol, rec.exchange, rec.instrument_token, rec.lot_size))
                continue
            expiry = None if str(leg.expiry).upper() in {"NEAREST_WEEKLY", "AUTO", ""} else leg.expiry
            matches = self.master.find_options(leg.instrument, leg.strike, leg.option_type.value, self.exchange, expiry)
            if not matches and expiry is None:
                nearest = self.master.nearest_expiry_options(leg.instrument, self.exchange)
                if nearest:
                    matches = self.master.find_options(leg.instrument, leg.strike, leg.option_type.value, self.exchange, nearest.isoformat())
            if not matches:
                reasons.append(f"No tradingsymbol for {leg.symbol_hint}; check instrument master/expiry/strike")
                continue
            rec = matches[0]
            resolved.append(leg.with_broker_symbol(rec.tradingsymbol, rec.exchange, rec.instrument_token, rec.lot_size))
            reasons.append(f"Resolved {leg.symbol_hint} -> {rec.exchange}:{rec.tradingsymbol}")
        return ResolveResult(resolved, len(resolved)==len(legs), reasons)
