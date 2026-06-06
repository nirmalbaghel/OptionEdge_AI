from __future__ import annotations
from typing import Any, Dict, List

class OIUnwindingClassifier:
    """Classifies fresh writing vs unwinding using OI change and price change proxies."""
    def classify(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        events=[]; score=50.0; writing=0; unwinding=0
        for r in rows:
            k=float(r.get('strike') or 0)
            for side in ('ce','pe'):
                oi_ch=float(r.get(f'{side}_oi_change') or (float(r.get(f'{side}_oi') or 0)-float(r.get(f'{side}_prev_oi') or r.get(f'{side}_oi') or 0)))
                ltp=float(r.get(f'{side}_ltp') or 0); prev=float(r.get(f'{side}_prev_ltp') or ltp)
                px_ch=ltp-prev
                label='UNCHANGED'
                if oi_ch>0 and px_ch>=0: label='LONG_BUILDUP'
                elif oi_ch>0 and px_ch<0: label='FRESH_WRITING'
                elif oi_ch<0 and px_ch>0: label='SHORT_COVERING'
                elif oi_ch<0 and px_ch<=0: label='LONG_UNWINDING'
                if label=='FRESH_WRITING': writing+=1
                if 'UNWINDING' in label or label=='SHORT_COVERING': unwinding+=1
                if label!='UNCHANGED': events.append({'strike':k,'side':side.upper(),'classification':label,'oi_change':oi_ch,'price_change':round(px_ch,2)})
        if writing+unwinding>0: score=round(50+(writing-unwinding)/(writing+unwinding)*50,2)
        return {'score':score,'fresh_writing_count':writing,'unwinding_count':unwinding,'events':events[:40]}
