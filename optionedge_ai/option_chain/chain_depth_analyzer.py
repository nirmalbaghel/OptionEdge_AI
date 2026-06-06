from __future__ import annotations
from typing import Any, Dict, List

class ChainDepthAnalyzer:
    """Bid/ask depth imbalance and executable spread quality analyzer."""
    def analyze(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        items=[]; total=0.0; n=0
        for r in rows:
            strike=float(r.get('strike') or 0)
            for side in ('ce','pe'):
                bid_qty=float(r.get(f'{side}_bid_qty') or r.get(f'{side}_depth_buy_qty') or 0)
                ask_qty=float(r.get(f'{side}_ask_qty') or r.get(f'{side}_depth_sell_qty') or 0)
                denom=bid_qty+ask_qty
                imb=(bid_qty-ask_qty)/denom if denom>0 else 0.0
                bid=float(r.get(f'{side}_bid') or 0); ask=float(r.get(f'{side}_ask') or 0); mid=float(r.get(f'{side}_mid') or ((bid+ask)/2 if bid>0 and ask>0 else r.get(f'{side}_ltp') or 0))
                spread=(ask-bid)/mid*100 if mid and ask>=bid>0 else None
                executable = denom>0 and spread is not None and spread <= 1.5
                items.append({'strike':strike,'side':side.upper(),'depth_imbalance':round(imb,4),'bid_qty':bid_qty,'ask_qty':ask_qty,'spread_pct':round(spread,4) if spread is not None else None,'executable':executable})
                total += abs(imb)*100 if denom>0 else 50
                n += 1
        return {'score':round(max(0,100-(total/max(1,n))),2),'items':items}
