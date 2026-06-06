from __future__ import annotations


class SlippageGuard:
    def approved(self, expected_slippage_pct: float, max_slippage_pct: float) -> bool:
        return float(expected_slippage_pct or 999.0) <= float(max_slippage_pct or 0.0)
