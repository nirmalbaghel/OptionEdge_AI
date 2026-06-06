from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List


@dataclass(frozen=True)
class MTFAvailabilityTruth:
    symbol: str
    decision_id: str = ""
    entry_timing_status: str = "UNAVAILABLE"
    required_timeframes: List[str] = field(default_factory=list)
    available_timeframes: List[str] = field(default_factory=list)
    missing_timeframes: List[str] = field(default_factory=list)
    skipped_timeframes: List[str] = field(default_factory=list)
    latest_available_candle_time_by_tf: Dict[str, Any] = field(default_factory=dict)
    mtf_cache_status_by_tf: Dict[str, str] = field(default_factory=dict)
    hot_path_skip_reason: str = ""
    data_source_by_tf: Dict[str, str] = field(default_factory=dict)
    is_prewarmed_by_tf: Dict[str, bool] = field(default_factory=dict)
    trade_permission_impact: str = "WAIT"
    confidence_penalty: float = 0.0
    operator_message: str = ""
    created_at: str = ""
    schema_version: str = "v11_28_141"

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


def build_mtf_availability_truth(
    symbol: str,
    mtf: Dict[str, List[Dict[str, Any]]] | None,
    *,
    decision_id: str = "",
    required_timeframes: List[str] | None = None,
    degraded_rows: List[Dict[str, Any]] | None = None,
    require_all: bool = False,
) -> MTFAvailabilityTruth:
    required = list(required_timeframes or ["1m", "3m", "5m", "15m", "30m"])
    mtf = mtf or {}
    degraded_rows = list(degraded_rows or [])
    skipped_by_tf: Dict[str, str] = {}
    for row in degraded_rows:
        tf = str(row.get("timeframe") or "").strip()
        if tf:
            skipped_by_tf[tf] = str(row.get("reason") or "SKIPPED_HOT_PATH")
    available: List[str] = []
    missing: List[str] = []
    latest: Dict[str, Any] = {}
    cache_status: Dict[str, str] = {}
    data_source: Dict[str, str] = {}
    prewarmed: Dict[str, bool] = {}
    for tf in required:
        candles = list(mtf.get(tf) or [])
        if candles:
            available.append(tf)
            last = candles[-1] or {}
            latest[tf] = last.get("date") or last.get("timestamp") or last.get("time") or len(candles)
            cache_status[tf] = "AVAILABLE"
            data_source[tf] = "LIVE_OR_CACHE"
            prewarmed[tf] = True
        else:
            missing.append(tf)
            cache_status[tf] = "SKIPPED_HOT_PATH" if tf in skipped_by_tf else "MISSING"
            data_source[tf] = "NONE"
            prewarmed[tf] = False
    skipped = sorted(skipped_by_tf)
    hot_reason = "; ".join(f"{tf}:{reason}" for tf, reason in skipped_by_tf.items())
    if not missing:
        status = "AVAILABLE"
        impact = "NONE"
        penalty = 0.0
        msg = "Required MTF entry timing data is available."
    elif skipped:
        status = "SKIPPED_HOT_PATH" if len(missing) == len(required) else "DEGRADED"
        impact = "BLOCK" if require_all else "REDUCE_CONFIDENCE"
        penalty = min(50.0, 10.0 * len(missing))
        msg = "MTF entry timing is degraded because required lower-timeframe data was skipped or unavailable; no fake confirmation was created."
    else:
        status = "UNAVAILABLE" if len(missing) == len(required) else "DEGRADED"
        impact = "BLOCK" if require_all else "WAIT"
        penalty = min(50.0, 10.0 * len(missing))
        msg = "MTF entry timing is missing required timeframes; decision must treat entry timing as degraded/unavailable."
    return MTFAvailabilityTruth(
        symbol=str(symbol or "UNKNOWN"),
        decision_id=str(decision_id or ""),
        entry_timing_status=status,
        required_timeframes=required,
        available_timeframes=available,
        missing_timeframes=missing,
        skipped_timeframes=skipped,
        latest_available_candle_time_by_tf=latest,
        mtf_cache_status_by_tf=cache_status,
        hot_path_skip_reason=hot_reason,
        data_source_by_tf=data_source,
        is_prewarmed_by_tf=prewarmed,
        trade_permission_impact=impact,
        confidence_penalty=penalty,
        operator_message=msg,
        created_at=datetime.now().isoformat(),
    )
