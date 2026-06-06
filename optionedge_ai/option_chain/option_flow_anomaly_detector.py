from __future__ import annotations
from typing import Any, Dict, List

class OptionFlowAnomalyDetector:
    """Detects volume/OI anomalies that often precede expiry pinning or breakouts."""
    def analyze(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        anomalies=[]; score=0.0
        for r in rows:
            strike=float(r.get('strike') or 0)
            for side in ('ce','pe'):
                vol=float(r.get(f'{side}_volume') or 0); oi=float(r.get(f'{side}_oi') or 0)
                prev_vol=float(r.get(f'{side}_avg_volume') or r.get(f'{side}_prev_volume') or 0)
                vol_z=(vol/(prev_vol+1.0)) if prev_vol>0 else 0.0
                turnover=vol/(oi+1.0) if oi>=0 else 0.0
                if vol_z>=3.0 or turnover>=0.75:
                    severity=min(100.0, max(vol_z*15, turnover*80))
                    anomalies.append({'strike':strike,'side':side.upper(),'volume':vol,'oi':oi,'volume_z_proxy':round(vol_z,2),'turnover':round(turnover,3),'severity':round(severity,2)})
                    score=max(score,severity)
        anomalies.sort(key=lambda x:x['severity'], reverse=True)
        return {'score':round(score,2),'anomalies':anomalies[:25]}
