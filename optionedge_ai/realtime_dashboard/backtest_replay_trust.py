"""Backtest Replay Pro / Real Option Replay Trust data contract.

Phase 18 dashboard-only aggregation. This module reads already-published
backtest/replay/result/option-premium/decision rows supplied by
``RealtimeDashboardDataService``. It never calls broker APIs, never fetches
historical data, never places orders and never recomputes live decisions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

REPLAY_TRUTH_MODES = {
    "REAL_OPTION_PREMIUM",
    "PARTIAL_OPTION_PREMIUM",
    "INDEX_PROXY",
    "DATA_MISSING",
    "UNKNOWN",
}
TRUST_WARNING_CODES = {
    "OPTION_PREMIUM_MISSING",
    "INDEX_PROXY_USED",
    "PARTIAL_OPTION_DATA",
    "LOW_DATA_QUALITY",
    "MISSING_REPLAY_MANIFEST",
    "MISSING_LEG_REPLAY",
    "MISSING_EXIT_PRICE",
    "PNL_NOT_TRUSTED",
    "BACKTEST_RESULT_INCOMPLETE",
}


def _now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", [], {}):
            return value
    return default


def _safe_float(value: Any, default: float | None = None) -> float | None:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _safe_bool(value: Any) -> bool:
    return str(value).strip().lower() in {"1", "true", "yes", "y", "pass", "passed", "complete", "available", "real"}


def _record_symbol(record: dict[str, Any]) -> str:
    direct = _first(record.get("selected_symbol"), record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if direct:
        text = str(direct).upper()
        if "BANKNIFTY" in text:
            return "BANKNIFTY"
        if "NIFTY" in text:
            return "NIFTY"
        return text
    blob = " ".join(str(record.get(k, "")) for k in ("trade_id", "decision_id", "tradingsymbol", "message", "source_dataset"))
    up = blob.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return ""


def _for_symbol(rows: Iterable[dict[str, Any]] | None, symbol: str | None) -> list[dict[str, Any]]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    target = str(symbol or "ALL").upper()
    if target in {"", "ALL"}:
        return normalized
    return [r for r in normalized if not _record_symbol(r) or _record_symbol(r) == target]


def _time_key(row: dict[str, Any]) -> str:
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("entry_time"), row.get("replay_time"), row.get("candle_time"), default=""))


def _latest(rows: Iterable[dict[str, Any]] | None) -> dict[str, Any]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    if not normalized:
        return {}
    return sorted(normalized, key=_time_key)[-1]


def classify_replay_truth(
    *,
    replay_rows: Iterable[dict[str, Any]] | None = None,
    option_premium_rows: Iterable[dict[str, Any]] | None = None,
    manifest_rows: Iterable[dict[str, Any]] | None = None,
    source_mode: Any = None,
    option_data_coverage_pct: Any = None,
) -> str:
    """Classify replay truth from published metadata only."""
    rows = [r for r in (replay_rows or []) if isinstance(r, dict)]
    premiums = [r for r in (option_premium_rows or []) if isinstance(r, dict)]
    manifests = [r for r in (manifest_rows or []) if isinstance(r, dict)]
    mode_text = str(source_mode or " ".join(str(_first(r.get("replay_truth_mode"), r.get("truth_mode"), r.get("source_mode"), r.get("proxy_mode"), r.get("source_dataset"), default="")) for r in rows + manifests)).upper()
    if "INDEX_PROXY" in mode_text or "PROXY" in mode_text:
        return "INDEX_PROXY"
    if "REAL_OPTION_PREMIUM" in mode_text or "REAL OPTION" in mode_text:
        return "REAL_OPTION_PREMIUM"
    if "PARTIAL_OPTION_PREMIUM" in mode_text or "PARTIAL" in mode_text:
        return "PARTIAL_OPTION_PREMIUM"
    coverage = _safe_float(option_data_coverage_pct, None)
    if not rows and not premiums and not manifests:
        return "DATA_MISSING"
    if premiums and (coverage is None or coverage >= 95.0) and (manifests or any(_safe_bool(r.get("manifest_complete")) for r in rows)):
        return "REAL_OPTION_PREMIUM"
    if premiums or (coverage is not None and coverage > 0):
        return "PARTIAL_OPTION_PREMIUM"
    if rows:
        return "INDEX_PROXY" if any("PROXY" in str(r).upper() for r in rows) else "UNKNOWN"
    return "DATA_MISSING"


def build_trust_warnings(
    *,
    replay_truth_mode: str,
    data_quality_score: Any = None,
    option_data_coverage_pct: Any = None,
    replay_manifest_status: Any = None,
    option_premium_rows: Iterable[dict[str, Any]] | None = None,
    strategy_leg_rows: Iterable[dict[str, Any]] | None = None,
    exit_spread_value: Any = None,
    net_pnl: Any = None,
) -> list[dict[str, Any]]:
    warnings: list[dict[str, Any]] = []

    def add(code: str, severity: str, message: str) -> None:
        warnings.append({"warning_code": code, "severity": severity, "message": message})

    premiums = [r for r in (option_premium_rows or []) if isinstance(r, dict)]
    legs = [r for r in (strategy_leg_rows or []) if isinstance(r, dict)]
    quality = _safe_float(data_quality_score, None)
    coverage = _safe_float(option_data_coverage_pct, None)
    manifest = str(replay_manifest_status or "").upper()
    if replay_truth_mode == "INDEX_PROXY":
        add("INDEX_PROXY_USED", "WARNING", "Replay uses index proxy. Exact option premium P&L is not trusted.")
    if replay_truth_mode in {"DATA_MISSING", "UNKNOWN"} or not premiums:
        add("OPTION_PREMIUM_MISSING", "CRITICAL", "Published option premium replay rows are missing.")
    if replay_truth_mode == "PARTIAL_OPTION_PREMIUM" or (coverage is not None and coverage < 95.0):
        add("PARTIAL_OPTION_DATA", "WARNING", "Option replay coverage is partial; trust result with caution.")
    if quality is not None and quality < 80.0:
        add("LOW_DATA_QUALITY", "WARNING", "Replay data quality score is below institutional threshold.")
    if not manifest or manifest in {"MISSING", "NOT_FOUND", "UNKNOWN", "FALSE"}:
        add("MISSING_REPLAY_MANIFEST", "WARNING", "Replay manifest is missing or not verified.")
    if not legs:
        add("MISSING_LEG_REPLAY", "WARNING", "Replay strategy leg rows are missing.")
    if exit_spread_value in (None, "", "None", "null"):
        add("MISSING_EXIT_PRICE", "WARNING", "Exit spread/price is missing, so final replay P&L may be incomplete.")
    if net_pnl in (None, "", "None", "null") or replay_truth_mode in {"INDEX_PROXY", "DATA_MISSING", "UNKNOWN"}:
        add("PNL_NOT_TRUSTED", "CRITICAL", "Replay P&L is not fully trusted from published option-premium truth.")
    if replay_truth_mode in {"DATA_MISSING", "UNKNOWN"}:
        add("BACKTEST_RESULT_INCOMPLETE", "CRITICAL", "Backtest replay result is incomplete or unavailable.")
    return warnings


@dataclass(frozen=True)
class BacktestReplayTrustDataContract:
    selected_symbol: str = "ALL"
    replay_date: str = ""
    mode: str = ""
    replay_truth_mode: str = "DATA_MISSING"
    data_quality_score: Any = ""
    option_data_coverage_pct: Any = ""
    candle_coverage_pct: Any = ""
    replay_manifest_status: str = "MISSING"
    source_dataset: str = ""
    source_contract: dict[str, Any] = field(default_factory=dict)
    selected_strategy: str = ""
    trade_id: str = ""
    decision_id: str = ""
    entry_time: str = ""
    exit_time: str = ""
    entry_spread_value: Any = ""
    exit_spread_value: Any = ""
    gross_pnl: Any = ""
    net_pnl: Any = ""
    pnl_state: str = "UNKNOWN"
    replay_timeline_rows: list[dict[str, Any]] = field(default_factory=list)
    decision_journey_rows: list[dict[str, Any]] = field(default_factory=list)
    strategy_leg_rows: list[dict[str, Any]] = field(default_factory=list)
    option_premium_rows: list[dict[str, Any]] = field(default_factory=list)
    data_quality_rows: list[dict[str, Any]] = field(default_factory=list)
    trust_warning_rows: list[dict[str, Any]] = field(default_factory=list)
    unavailable_reason: str = ""
    safety_contract: dict[str, Any] = field(default_factory=dict)
    empty_state: dict[str, Any] = field(default_factory=dict)
    summary: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class BacktestReplayTrustBuilder:
    """Build Backtest Replay Trust from already-published rows only."""

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        replay_date: str | None = None,
        mode: str | None = None,
        backtest_reports: Iterable[dict[str, Any]] | None = None,
        replay_rows: Iterable[dict[str, Any]] | None = None,
        datewise_rows: Iterable[dict[str, Any]] | None = None,
        option_replay_rows: Iterable[dict[str, Any]] | None = None,
        option_premium_rows: Iterable[dict[str, Any]] | None = None,
        decision_truth_rows: Iterable[dict[str, Any]] | None = None,
        strategy_scenario: dict[str, Any] | None = None,
        position_risk: dict[str, Any] | None = None,
        execution_truth: dict[str, Any] | None = None,
        cmv_manifest_rows: Iterable[dict[str, Any]] | None = None,
    ) -> BacktestReplayTrustDataContract:
        symbol = selected_symbol or "ALL"
        reports = _for_symbol(backtest_reports, symbol)
        replay = _for_symbol(replay_rows, symbol)
        datewise = _for_symbol(datewise_rows, symbol)
        option_replay = _for_symbol(option_replay_rows, symbol)
        premiums = _for_symbol(option_premium_rows, symbol)
        decisions = _for_symbol(decision_truth_rows, symbol)
        manifests = _for_symbol(cmv_manifest_rows, symbol)
        all_replay_rows = replay + datewise + reports + option_replay
        latest = _latest(all_replay_rows) or _latest(reports) or {}
        scenario = strategy_scenario or {}
        pos = position_risk or {}
        exe = execution_truth or {}
        pos_rows = pos.get("rows") if isinstance(pos.get("rows"), list) else []
        pos_latest = _latest(pos_rows) or {}
        exe_rows = exe.get("rows") if isinstance(exe.get("rows"), list) else []
        exe_latest = _latest(exe_rows) or {}
        strategy_leg_rows = []
        for source in (latest, scenario, pos_latest, exe_latest):
            if isinstance(source, dict):
                legs = _first(source.get("strategy_leg_rows"), source.get("legs"), source.get("leg_rows"), default=[])
                if isinstance(legs, list):
                    strategy_leg_rows.extend([dict(x) for x in legs if isinstance(x, dict)])
        strategy_leg_rows = strategy_leg_rows[:500]
        replay_date_value = str(_first(replay_date, latest.get("replay_date"), latest.get("date"), latest.get("trade_date"), default=""))
        selected_strategy = str(_first(latest.get("selected_strategy"), latest.get("strategy"), scenario.get("strategy"), pos_latest.get("strategy"), default=""))
        data_quality_score = _first(latest.get("data_quality_score"), latest.get("quality_score"), (manifests[-1] if manifests else {}).get("quality_score"), default="")
        option_coverage = _first(latest.get("option_data_coverage_pct"), latest.get("option_coverage_pct"), latest.get("coverage_pct"), default=(100.0 if premiums else ""))
        candle_coverage = _first(latest.get("candle_coverage_pct"), latest.get("underlying_coverage_pct"), default="")
        manifest_status = str(_first(latest.get("replay_manifest_status"), latest.get("manifest_status"), (manifests[-1] if manifests else {}).get("status"), default="MISSING")).upper()
        source_dataset = str(_first(latest.get("source_dataset"), latest.get("dataset"), latest.get("source"), default=""))
        truth_mode = classify_replay_truth(
            replay_rows=all_replay_rows,
            option_premium_rows=premiums,
            manifest_rows=manifests,
            source_mode=_first(latest.get("replay_truth_mode"), latest.get("truth_mode"), latest.get("source_mode"), latest.get("proxy_mode"), default=""),
            option_data_coverage_pct=option_coverage,
        )
        entry_spread = _first(latest.get("entry_spread_value"), scenario.get("entry_spread_value"), pos_latest.get("entry_spread_value"), default="")
        exit_spread = _first(latest.get("exit_spread_value"), latest.get("exit_price"), pos_latest.get("exit_spread_value"), default="")
        net_pnl = _first(latest.get("net_pnl"), latest.get("pnl"), pos_latest.get("booked_pnl"), default="")
        gross_pnl = _first(latest.get("gross_pnl"), net_pnl, default="")
        warnings = build_trust_warnings(
            replay_truth_mode=truth_mode,
            data_quality_score=data_quality_score,
            option_data_coverage_pct=option_coverage,
            replay_manifest_status=manifest_status,
            option_premium_rows=premiums,
            strategy_leg_rows=strategy_leg_rows,
            exit_spread_value=exit_spread,
            net_pnl=net_pnl,
        )
        unavailable = "" if truth_mode in {"REAL_OPTION_PREMIUM", "PARTIAL_OPTION_PREMIUM", "INDEX_PROXY"} else "REPLAY_DATA_MISSING"
        if truth_mode == "INDEX_PROXY":
            unavailable = "INDEX_PROXY_USED"
        elif truth_mode == "PARTIAL_OPTION_PREMIUM":
            unavailable = "PARTIAL_OPTION_DATA"
        empty = truth_mode == "DATA_MISSING" and not all_replay_rows and not premiums
        safety = {
            "read_published_rows_only": True,
            "broker_kite_call": False,
            "telegram_api_call": False,
            "order_api_call": False,
            "historical_fetch_from_dashboard": False,
            "decision_recompute_from_dashboard": False,
            "fake_dummy_values": False,
        }
        return BacktestReplayTrustDataContract(
            selected_symbol=symbol,
            replay_date=replay_date_value,
            mode=str(mode or _first(latest.get("mode"), latest.get("execution_mode"), default="")),
            replay_truth_mode=truth_mode,
            data_quality_score=data_quality_score,
            option_data_coverage_pct=option_coverage,
            candle_coverage_pct=candle_coverage,
            replay_manifest_status=manifest_status,
            source_dataset=source_dataset,
            source_contract={
                "contract": "READ_ONLY_PUBLISHED_BACKTEST_REPLAY_ROWS",
                "broker_kite_call": False,
                "historical_fetch_from_dashboard": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
            },
            selected_strategy=selected_strategy,
            trade_id=str(_first(latest.get("trade_id"), scenario.get("trade_id"), pos_latest.get("trade_id"), exe_latest.get("trade_id"), default="")),
            decision_id=str(_first(latest.get("decision_id"), scenario.get("decision_id"), pos_latest.get("decision_id"), exe_latest.get("decision_id"), default="")),
            entry_time=str(_first(latest.get("entry_time"), pos_latest.get("entry_time"), default="")),
            exit_time=str(_first(latest.get("exit_time"), pos_latest.get("exit_time"), default="")),
            entry_spread_value=entry_spread,
            exit_spread_value=exit_spread,
            gross_pnl=gross_pnl,
            net_pnl=net_pnl,
            pnl_state=str(_first(latest.get("pnl_state"), pos_latest.get("pnl_state"), default="UNKNOWN")),
            replay_timeline_rows=all_replay_rows[:1000],
            decision_journey_rows=decisions[:1000],
            strategy_leg_rows=strategy_leg_rows,
            option_premium_rows=premiums[:1000],
            data_quality_rows=(manifests + [latest] if latest else manifests)[:500],
            trust_warning_rows=warnings,
            unavailable_reason=unavailable,
            safety_contract=safety,
            empty_state={
                "is_empty": empty,
                "fake_rows": False,
                "safe_state": "DATA_MISSING" if empty else truth_mode,
                "message": "No published replay/option-premium rows found. No fake trades, option prices or P&L are generated." if empty else "Replay trust contract built from published rows only.",
            },
            summary={
                "replay_truth_mode": truth_mode,
                "warning_count": len(warnings),
                "timeline_rows": len(all_replay_rows),
                "option_premium_rows": len(premiums),
                "decision_rows": len(decisions),
                "trusted_pnl": truth_mode == "REAL_OPTION_PREMIUM" and not any(w["warning_code"] in {"PNL_NOT_TRUSTED", "MISSING_EXIT_PRICE"} for w in warnings),
                "generated_at": _now_iso(),
            },
            drilldown_links=[
                {"title": "Strategy Payoff + Scenario Matrix", "page_id": "strategyscenario", "reason": "Review selected strategy payoff and scenario risk."},
                {"title": "Position Risk Monitor", "page_id": "positionrisk", "reason": "Compare replay result with open/closed position risk."},
                {"title": "Decision Truth Journey", "page_id": "decisiontruth", "reason": "Inspect candle-by-candle decision gates and explanations."},
                {"title": "Trade Review Journal", "page_id": "tradereviewjournal", "reason": "Review replay-linked trade outcome and post-trade loss reasons."},
            ],
        )


def build_backtest_replay_trust(**kwargs: Any) -> BacktestReplayTrustDataContract:
    return BacktestReplayTrustBuilder().build(**kwargs)
