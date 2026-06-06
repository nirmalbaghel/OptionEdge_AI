from __future__ import annotations
from typing import List
from .models import ExpiryVolSurface, TermStructureSnapshot


class TermStructureEngine:
    def evaluate(self, surfaces: List[ExpiryVolSurface]) -> TermStructureSnapshot:
        valid = [s for s in surfaces if s.atm_iv and s.atm_iv > 0]
        valid = sorted(valid, key=lambda s: s.dte_days)
        if not valid:
            return TermStructureSnapshot("UNKNOWN", "", "", 0.0, 0.0, 0.0, "UNKNOWN", True, "NO_TRADE_TERM_STRUCTURE_UNAVAILABLE", warnings=["NO_VALID_EXPIRY_SURFACES"])
        front = valid[0]
        nxt = valid[1] if len(valid) > 1 else valid[0]
        spread = float(front.atm_iv or 0.0) - float(nxt.atm_iv or front.atm_iv or 0.0)
        if len(valid) == 1:
            state = "SINGLE_EXPIRY_ONLY"
            event = False
            rec = "Only one expiry available; term-structure gate remains conservative."
        elif spread >= 0.04:
            state = "FRONT_IV_INVERSION"
            event = True
            rec = "Front IV is rich versus next expiry; avoid naked option buying and same-day decay traps."
        elif spread <= -0.04:
            state = "CONTANGO_LOW_FRONT_IV"
            event = False
            rec = "Front IV is cheaper; debit spreads/backspreads can be considered only if trend breakout is strong."
        else:
            state = "NORMAL_TERM_STRUCTURE"
            event = False
            rec = "Term structure is normal; use regime/EV gate for strategy choice."
        return TermStructureSnapshot(front.instrument, front.expiry, nxt.expiry, round(float(front.atm_iv or 0), 6), round(float(nxt.atm_iv or 0), 6), round(spread, 6), state, event, rec, expiries=[s.to_dict() for s in valid[:8]], warnings=front.warnings + ([] if nxt is front else nxt.warnings))
