from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import time as dtime
from typing import Any, Dict


VALID_MARKET_TIME_STATES = {
    "MARKET_OPEN", "OPENING_15M", "MID_SESSION", "LUNCH_CHOP", "CLOSING_GAMMA",
    "NO_NEW_TRADE_AFTER_CUTOFF", "MARKET_CLOSED", "OUT_OF_MARKET",
}

@dataclass(frozen=True)
class MarketTimeTaxonomyTruth:
    original_time_segment: str
    normalized_time_segment: str
    market_session: str = "UNKNOWN"
    reason: str = ""
    schema_version: str = "v11_28_141"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def normalize_market_time_segment(segment: Any, *, market_session: Any = "", current_time: Any = None) -> MarketTimeTaxonomyTruth:
    original = str(segment or "UNKNOWN").upper()
    session = str(market_session or "").upper()
    normalized = original if original in VALID_MARKET_TIME_STATES else "MARKET_OPEN"
    reason = "PASSTHROUGH"
    try:
        t = current_time.time() if hasattr(current_time, "time") else current_time
        if session == "MARKET_OPEN" and original == "OUT_OF_MARKET":
            if isinstance(t, dtime) and t >= dtime(15, 20):
                normalized = "NO_NEW_TRADE_AFTER_CUTOFF"
                reason = "MARKET_OPEN_FINAL_MINUTES_NORMALIZED"
            else:
                normalized = "MARKET_OPEN"
                reason = "MARKET_SESSION_OVERRIDES_OUT_OF_MARKET"
    except Exception:
        if session == "MARKET_OPEN" and original == "OUT_OF_MARKET":
            normalized = "MARKET_OPEN"
            reason = "MARKET_SESSION_OVERRIDES_OUT_OF_MARKET"
    if session == "MARKET_CLOSED":
        normalized = "MARKET_CLOSED"
        reason = "EXCHANGE_SESSION_CLOSED"
    return MarketTimeTaxonomyTruth(original, normalized, session or "UNKNOWN", reason)
