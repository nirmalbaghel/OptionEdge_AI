from __future__ import annotations
class AlphaVolatilityEngine:
    def score(self, vol_context):
        state=(vol_context or {}).get('state') if isinstance(vol_context,dict) else getattr(vol_context,'state','NORMAL')
        return {'volatility_state': state or 'NORMAL', 'volatility_score': 55}
