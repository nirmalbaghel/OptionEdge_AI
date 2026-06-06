from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, Iterable, List


@dataclass(frozen=True)
class ExpiryUniverseTruth:
    symbol: str
    selected_expiry: str = ""
    available_expiries: List[str] = field(default_factory=list)
    nearest_weekly: str = ""
    next_weekly: str = ""
    monthly_expiry: str = ""
    expiry_universe_status: str = "UNAVAILABLE"
    term_structure_status: str = "UNAVAILABLE"
    strategy_limitations: List[str] = field(default_factory=list)
    expiry_source: str = "BROKER_INSTRUMENT_MASTER"
    expiry_resolution_ms: float = 0.0
    expiry_data_freshness_status: str = "UNKNOWN"
    config_horizon: str = "nearest,next_weekly,monthly"
    tradable_expiry_count: int = 0
    analysis_expiry_count: int = 0
    schema_version: str = "v11_28_141"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_expiry_universe_truth(symbol: str, selected_expiry: str, expiries: Iterable[Any] | None, *, elapsed_ms: float = 0.0, source: str = "BROKER_INSTRUMENT_MASTER") -> ExpiryUniverseTruth:
    unique = []
    for x in expiries or []:
        s = str(x or "").strip()
        if s and s not in unique:
            unique.append(s)
    unique.sort()
    selected = str(selected_expiry or (unique[0] if unique else ""))
    nearest = unique[0] if unique else ""
    next_weekly = unique[1] if len(unique) > 1 else ""
    monthly = unique[-1] if len(unique) >= 3 else ""
    limitations: List[str] = []
    if not unique:
        status = "UNAVAILABLE"
        term = "UNAVAILABLE"
        limitations.append("No broker/instrument expiry universe was available; no fake expiries generated.")
    elif len(unique) == 1:
        status = "SINGLE_EXPIRY_ONLY"
        term = "CONSERVATIVE_SINGLE_EXPIRY"
        limitations.append("Only one expiry is available; term-structure, calendar, next-week and monthly comparison remain limited.")
    elif len(unique) == 2:
        status = "PARTIAL"
        term = "PARTIAL_TERM_STRUCTURE"
        limitations.append("Nearest and next expiry are available, but monthly expiry is not separately confirmed.")
    else:
        status = "COMPLETE"
        term = "TERM_STRUCTURE_AVAILABLE"
    return ExpiryUniverseTruth(
        symbol=str(symbol or "UNKNOWN"),
        selected_expiry=selected,
        available_expiries=unique,
        nearest_weekly=nearest,
        next_weekly=next_weekly,
        monthly_expiry=monthly,
        expiry_universe_status=status,
        term_structure_status=term,
        strategy_limitations=limitations,
        expiry_source=source,
        expiry_resolution_ms=round(float(elapsed_ms or 0.0), 3),
        expiry_data_freshness_status="CURRENT_INSTRUMENT_MASTER" if unique else "UNAVAILABLE",
        tradable_expiry_count=len(unique),
        analysis_expiry_count=len(unique),
    )
