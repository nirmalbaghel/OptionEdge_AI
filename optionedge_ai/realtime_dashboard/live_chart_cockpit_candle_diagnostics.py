"""Live Chart Cockpit candle diagnostics for v11_28_147_4.

Read-only transformation helpers. They never fetch broker data, never write files
and never fabricate OHLC candles. The goal is to make the Live Chart Cockpit
institutional-grade even when chartable OHLC rows are missing.
"""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime
from typing import Any, Iterable, Mapping

OLD_GENERIC_CANDLE_MESSAGE = "No candle data found for selected instrument/timeframe. Configure candle logging or connect dashboard to live snapshot candle store."


def _first(row: Mapping[str, Any] | None, *keys: str, default: Any = "") -> Any:
    row = row or {}
    for key in keys:
        if key in row and row.get(key) not in (None, "", "None", "null"):
            return row.get(key)
    return default


def _rows(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [dict(x) for x in value if isinstance(x, Mapping)]
    return []


def _symbol(row: Mapping[str, Any]) -> str:
    value = _first(row, "instrument", "symbol", "underlying", "index", default="")
    return str(value or "").upper()


def _timeframe(row: Mapping[str, Any]) -> str:
    value = _first(row, "timeframe", "tf", "interval", "candle_timeframe", default="")
    return normalize_timeframe(value)


def normalize_timeframe(value: Any) -> str:
    text = str(value or "").strip().lower().replace(" ", "")
    aliases = {
        "1min": "1m", "1minute": "1m", "one_minute": "1m", "oneminute": "1m",
        "3min": "3m", "3minute": "3m", "three_minute": "3m",
        "5min": "5m", "5minute": "5m", "five_minute": "5m",
        "15min": "15m", "15minute": "15m", "fifteen_minute": "15m",
        "30min": "30m", "30minute": "30m", "thirty_minute": "30m",
        "60min": "1h", "60minute": "1h", "1hour": "1h", "hour": "1h",
    }
    return aliases.get(text, text or "5m")


def _latest(rows: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    values = [dict(r) for r in rows if isinstance(r, Mapping)]
    if not values:
        return {}
    def key(row: Mapping[str, Any]) -> str:
        return str(_first(row, "timestamp", "logged_at", "created_at", "time", "date", default=""))
    return sorted(values, key=key)[-1]


def _count_ohlc(rows: Iterable[Mapping[str, Any]], instrument: str, timeframe: str) -> tuple[int, list[str], list[str]]:
    wanted_symbol = (instrument or "").upper()
    wanted_tf = normalize_timeframe(timeframe)
    instruments: set[str] = set()
    timeframes: set[str] = set()
    count = 0
    for row in rows:
        sym = _symbol(row)
        tf = _timeframe(row)
        if sym:
            instruments.add(sym)
        if tf:
            timeframes.add(tf)
        if (not wanted_symbol or sym in {"", wanted_symbol}) and (not wanted_tf or tf in {"", wanted_tf}):
            if all(_first(row, k, k.upper(), default="") not in (None, "", "None") for k in ("open", "high", "low", "close")):
                count += 1
    return count, sorted(instruments), sorted(timeframes)


def build_live_chart_cockpit_diagnostics(
    *,
    candles: list[dict[str, Any]] | None,
    context_data: Mapping[str, Any] | None,
    instrument: str,
    timeframe: str,
    start: str | None,
    end: str | None,
    candle_enabled: bool = True,
    searched_sources: list[str] | None = None,
) -> dict[str, Any]:
    """Return a diagnostic data contract for the Live Chart Cockpit.

    It deliberately distinguishes real OHLC availability from fallback decision
    context. Fallback context can explain the chart state, but it is not an OHLC
    chart and must never be treated as executable candle truth.
    """
    candles = [dict(c) for c in (candles or [])]
    data = dict(context_data or {})
    timeframe_norm = normalize_timeframe(timeframe)
    chart_rows = _rows(data.get("chart_events")) + _rows(data.get("chart_intelligence"))
    decision_rows = _rows(data.get("decision_summary")) + _rows(data.get("decisions"))
    candle_truth_rows = (
        _rows(data.get("unified_candle_mtf_truth"))
        + _rows(data.get("unified_published_candle_mtf_truth"))
        + _rows(data.get("unified_market_data_truth"))
        + _rows(data.get("unified_published_market_data_truth"))
    )
    explicit_candle_rows = (
        _rows(data.get("candles"))
        + _rows(data.get("market_candles"))
        + _rows(data.get("mtf_candles"))
        + _rows(data.get("ohlcv"))
        + _rows(data.get("candle_data"))
        + _rows(data.get("technical_summary"))
    )
    all_candidate_rows = candle_truth_rows + explicit_candle_rows + chart_rows
    candidate_count, available_instruments, available_timeframes = _count_ohlc(all_candidate_rows, instrument, timeframe_norm)
    latest_chart = _latest(chart_rows)
    latest_decision = _latest(decision_rows)
    latest_truth = _latest(candle_truth_rows)
    chart_direction = _first(latest_chart, "final_direction", "chart_direction", "direction", default="") or _first(latest_decision, "final_direction", "chart_direction", default="")
    chart_score = _first(latest_chart, "chart_score", "score", default="") or _first(latest_decision, "chart_score", "final_score", default="")
    missing_tfs: set[str] = set()
    skipped_tfs: set[str] = set()
    for row in candle_truth_rows + decision_rows + chart_rows:
        raw_missing = _first(row, "missing_timeframes", "mtf_missing", "missing_tf", default="")
        raw_skipped = _first(row, "skipped_timeframes", "mtf_skipped", "skipped_tf", default="")
        for raw, target in ((raw_missing, missing_tfs), (raw_skipped, skipped_tfs)):
            if isinstance(raw, list):
                target.update(normalize_timeframe(x) for x in raw if x)
            elif raw:
                target.update(normalize_timeframe(x) for x in str(raw).replace(";", ",").split(",") if x.strip())
    candle_rows_found = len(candles)
    if candle_rows_found:
        status = "CANDLE_DATA_AVAILABLE"
        chart_render_status = "READY"
        unavailable_reason = ""
        fallback_used = False
        trade_impact = "NO_DASHBOARD_CANDLE_BLOCK"
        recommended = "Render real OHLC candles from the published candle source."
    elif chart_direction or chart_score or candle_truth_rows or decision_rows:
        status = "NO_OHLC_FALLBACK_DIAGNOSTIC_AVAILABLE"
        chart_render_status = "DIAGNOSTIC_ONLY_NO_OHLC"
        unavailable_reason = "OHLC chart unavailable because no candle rows were found for the selected filter. Fallback decision/MTF context is available."
        fallback_used = True
        trade_impact = "DASHBOARD_CHART_CONTEXT_ONLY_NOT_EXECUTABLE_CANDLE_TRUTH"
        recommended = "Connect Live Chart Cockpit to published OHLC candle store; use fallback context only for diagnostics."
    else:
        status = "NO_CANDLE_DATA"
        chart_render_status = "NO_CHARTABLE_DATA"
        unavailable_reason = "No candle data: no OHLC candle rows found for selected instrument/timeframe."
        fallback_used = False
        trade_impact = "CHART_CONFIRMATION_UNAVAILABLE"
        recommended = "Enable candle logging or connect dashboard to a read-only live snapshot candle store."
    latest_ts = ""
    if candles:
        latest_ts = str(_first(candles[-1], "time", "timestamp", "datetime", default=""))
    else:
        latest_ts = str(_first(latest_truth, "timestamp", "time", "logged_at", default="") or _first(latest_chart, "timestamp", "time", "logged_at", default=""))
    panel = {
        "title": "Live Chart Cockpit Candle Diagnostics",
        "message": unavailable_reason or "Real OHLC candle rows available for selected filter.",
        "selected_instrument": (instrument or "NIFTY").upper(),
        "selected_timeframe": timeframe_norm,
        "selected_start": start or "",
        "selected_end": end or "",
        "candle_source_checked": searched_sources or ["csv: candles/market_candles/mtf_candles/ohlcv", "sqlite: candles/market_candles/mtf_candles/ohlcv", "summary: unified_candle_mtf_truth/chart_events/decision_summary"],
        "candle_rows_found": candle_rows_found,
        "candidate_candle_rows_found": candidate_count,
        "latest_candle_timestamp": latest_ts,
        "available_instruments": available_instruments,
        "available_timeframes": available_timeframes,
        "missing_timeframes": sorted(missing_tfs),
        "skipped_timeframes": sorted(skipped_tfs),
        "chart_direction": chart_direction or "NOT_PUBLISHED",
        "chart_score": chart_score or "NOT_PUBLISHED",
        "data_truth_status": _first(latest_truth, "status", "truth_status", "data_status", default="NOT_PUBLISHED"),
        "trade_permission_impact": trade_impact,
        "next_action": recommended,
    }
    diagnostics = [
        panel["message"],
        f"Selected filter: {panel['selected_instrument']} / {panel['selected_timeframe']} / {start or ''}..{end or ''}",
        f"Candle rows found: {candle_rows_found}",
    ]
    if skipped_tfs:
        diagnostics.append("Skipped timeframes: " + ", ".join(sorted(skipped_tfs)))
    if missing_tfs:
        diagnostics.append("Missing timeframes: " + ", ".join(sorted(missing_tfs)))
    return {
        "status": status,
        "candle_data_status": status,
        "selected_instrument": panel["selected_instrument"],
        "selected_timeframe": panel["selected_timeframe"],
        "candle_rows_found": candle_rows_found,
        "candidate_candle_rows_found": candidate_count,
        "candle_source": "PUBLISHED_OHLC" if candle_rows_found else "DIAGNOSTIC_FALLBACK" if fallback_used else "NOT_FOUND",
        "candle_store_checked": panel["candle_source_checked"],
        "candle_logging_status": "ENABLED" if candle_enabled else "DISABLED",
        "live_snapshot_candle_store_status": "NOT_VERIFIED_READ_ONLY_DASHBOARD" if not candle_rows_found else "NOT_REQUIRED",
        "latest_candle_timestamp": latest_ts,
        "candle_freshness_status": "AVAILABLE" if candle_rows_found else "NO_OHLC",
        "available_instruments": available_instruments,
        "available_timeframes": available_timeframes,
        "missing_timeframes": sorted(missing_tfs),
        "skipped_timeframes": sorted(skipped_tfs),
        "chart_render_status": chart_render_status,
        "chart_unavailable_reason": unavailable_reason,
        "dashboard_fallback_used": fallback_used,
        "trade_permission_impact": trade_impact,
        "recommended_action": recommended,
        "diagnostics": diagnostics,
        "institutional_diagnostic_panel": panel,
        "old_generic_message_replaced": True,
        "fake_ohlc_generated": False,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
    }
