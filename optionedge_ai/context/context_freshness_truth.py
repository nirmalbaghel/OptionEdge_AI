from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict


@dataclass(frozen=True)
class ContextFreshnessTruth:
    context_name: str
    cache_status: str = "NOT_AVAILABLE"
    source_version: str = "UNKNOWN"
    build_ms: float = 0.0
    freshness_status: str = "UNAVAILABLE"
    context_data_date: str = ""
    market_date: str = ""
    is_intraday_live: bool = False
    schema_version: str = "v11_28_141"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def source_version_from_path(path: Any) -> str:
    try:
        p = Path(str(path))
        if p.exists():
            return f"mtime:{int(p.stat().st_mtime)}:size:{p.stat().st_size}"
    except Exception:
        pass
    return "UNKNOWN"


def infer_freshness(*, context_name: str, data_date: Any = None, market_date: Any = None, source_version: str = "UNKNOWN", build_ms: float = 0.0, cache_status: str = "UNKNOWN", is_intraday_live: bool = False) -> ContextFreshnessTruth:
    md = str(market_date or date.today().isoformat())
    dd = str(data_date or "")
    if is_intraday_live:
        freshness = "CURRENT"
    elif dd and dd == md:
        freshness = "CURRENT"
    elif dd:
        freshness = "PREVIOUS_AVAILABLE_ARCHIVE"
    else:
        freshness = "UNAVAILABLE"
    return ContextFreshnessTruth(
        context_name=str(context_name or "UNKNOWN"),
        cache_status=str(cache_status or "UNKNOWN"),
        source_version=str(source_version or "UNKNOWN"),
        build_ms=round(float(build_ms or 0.0), 3),
        freshness_status=freshness,
        context_data_date=dd,
        market_date=md,
        is_intraday_live=bool(is_intraday_live),
    )
