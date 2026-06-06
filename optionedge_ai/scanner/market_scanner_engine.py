from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, Iterable, List, Optional

from .multi_timeframe_scanner import MultiTimeframeScanner


class MarketScannerEngine:
    """Market-wide opportunity scanner.

    The scanner produces ranked opportunities only. It does not place trades and
    does not bypass strategy eligibility/risk gates.
    """

    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}
        self.scanner = MultiTimeframeScanner(self.config.get("timeframes") or ["5m", "15m", "30m", "1h", "1d"])
        self.min_score = float(self.config.get("min_opportunity_score", 45.0))

    def scan_market(self, market_data: Dict[str, Dict[str, Iterable[Any]]], previous_day_map: Optional[Dict[str, dict]] = None, mode: str = "PAPER") -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for instrument, candles_by_tf in (market_data or {}).items():
            snap = self.scanner.scan(instrument, candles_by_tf, previous_day=(previous_day_map or {}).get(instrument), mode=mode)
            row = snap.to_dict()
            row["eligible_for_decision_fusion"] = snap.opportunity_score >= self.min_score and snap.final_direction not in {"CONFLICT", "NEUTRAL"}
            rows.append(row)
        return sorted(rows, key=lambda r: (r.get("eligible_for_decision_fusion", False), r.get("opportunity_score", 0), r.get("confidence", 0)), reverse=True)

    def scan(self, market_data: Dict[str, Dict[str, Iterable[Any]]], **kwargs) -> List[Dict[str, Any]]:
        return self.scan_market(market_data, **kwargs)
