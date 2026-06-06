from __future__ import annotations
from math import sqrt
from typing import Any, Dict, List

class ExpectedMoveAnalyzer:
    """Expected move boundaries from ATM straddle and/or IV estimate."""
    def analyze(self, rows: List[Dict[str, Any]], spot: float, atm: float | None, t_years: float | None=None, iv: float | None=None) -> Dict[str, Any]:
        row=None
        if rows:
            row=min(rows, key=lambda r:abs(float(r.get('strike') or 0)-(atm or spot)))
        straddle=None
        if row:
            ce=float(row.get('ce_mid') or row.get('ce_ltp') or 0); pe=float(row.get('pe_mid') or row.get('pe_ltp') or 0)
            if ce>0 and pe>0: straddle=ce+pe
        if straddle is None and iv and t_years:
            straddle=spot*iv*sqrt(max(t_years,1/365))*0.8
        em=float(straddle or 0)
        return {'expected_move':round(em,2),'low':round(spot-em,2),'high':round(spot+em,2),'method':'ATM_STRADDLE' if straddle else 'UNAVAILABLE'}
