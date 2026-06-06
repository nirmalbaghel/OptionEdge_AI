from __future__ import annotations

from typing import Any, Dict, List

from optionedge_ai.data_truth.models import DataTruthCheck


class DataGapDetector:
    """Detects missing candles, empty option-chain zones and incomplete rows."""

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.required_timeframes = list(self._get("data_truth.required_timeframes", []))
        self.min_candles_per_tf = int(self._get("data_truth.min_candles_per_timeframe", 20))
        self.max_missing_selected_row_fields = int(self._get("data_truth.max_missing_selected_row_fields", 0))

    def evaluate(self, *, mtf: Dict[str, Any] | None = None, chain: Any = None) -> DataTruthCheck:
        reasons: List[str] = []
        diagnostics: Dict[str, Any] = {"timeframes": {}, "rows": len(list(getattr(chain, "strikes", []) or []))}
        mtf = mtf or {}
        for tf in self.required_timeframes:
            n = len(mtf.get(tf, []) or [])
            diagnostics["timeframes"][tf] = n
            if n < self.min_candles_per_tf:
                reasons.append(f"INSUFFICIENT_MTF_CANDLES:{tf}:{n}<{self.min_candles_per_tf}")
        rows = list(getattr(chain, "strikes", []) or [])
        missing_rows = 0
        required = ("strike", "ce_ltp", "pe_ltp", "ce_bid", "ce_ask", "pe_bid", "pe_ask")
        for r in rows:
            if any(k not in r or r.get(k) in (None, "") for k in required):
                missing_rows += 1
        diagnostics["incomplete_option_rows"] = missing_rows
        if missing_rows > self.max_missing_selected_row_fields:
            reasons.append(f"INCOMPLETE_OPTION_CHAIN_ROWS:{missing_rows}>{self.max_missing_selected_row_fields}")
        approved = not reasons
        score = 100.0 if approved else max(0.0, 100.0 - len(reasons) * 25.0)
        return DataTruthCheck("data_gap_detector", approved, "PASS" if approved else "BLOCK", "INFO" if approved else "BLOCK", score, "No data gaps detected" if approved else "; ".join(reasons), diagnostics | {"reasons": reasons})

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
