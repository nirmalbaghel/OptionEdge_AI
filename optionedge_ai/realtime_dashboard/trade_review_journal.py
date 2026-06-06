"""Trade Review Journal + Loss Reason Analytics data contract.

Phase 19 dashboard-only aggregation. This module reads already-published
trade, decision, execution, replay, position, strategy and alert rows supplied
by ``RealtimeDashboardDataService``. It never calls broker/Kite/Telegram APIs,
never fetches historical data, never places orders and never recomputes live
decisions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

LOSS_REASON_CODES = {
    "DIRECTION_WRONG", "LATE_ENTRY", "PREMIUM_DECAY", "IV_CRUSH", "WIDE_SPREAD_SLIPPAGE",
    "EXIT_DELAY", "PROTECTION_MISSING", "FILL_UNVERIFIED", "BROKER_DESYNC", "DATA_QUALITY",
    "OVERTRADING", "RULE_VIOLATION", "STRATEGY_MISMATCH", "UNKNOWN",
}

IMPROVEMENT_ACTION_CODES = {
    "BLOCK_SAME_PATTERN", "WAIT_FOR_PULLBACK", "REQUIRE_STRONGER_MTF", "REQUIRE_BETTER_BID_ASK",
    "BLOCK_SAME_DAY_EXPIRY", "FORCE_SPREAD_VALUE_SL", "REQUIRE_PROTECTION_VERIFIED", "REDUCE_SIZE",
    "COOL_DOWN", "REVIEW_MANUALLY", "NO_CHANGE_REQUIRED",
}

SAFETY_CONTRACT = {
    "read_published_rows_only": True,
    "broker_kite_call": False,
    "telegram_api_call": False,
    "order_api_call": False,
    "historical_fetch_from_dashboard": False,
    "decision_recompute_from_dashboard": False,
    "fake_dummy_values": False,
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


def _boolish(value: Any) -> bool | None:
    if isinstance(value, bool):
        return value
    text = str(value).strip().upper()
    if text in {"1", "TRUE", "YES", "Y", "PASS", "PASSED", "VERIFIED", "SYNCED", "OK", "SAFE", "PRESENT"}:
        return True
    if text in {"0", "FALSE", "NO", "N", "FAIL", "FAILED", "MISSING", "UNVERIFIED", "DESYNC", "MISMATCH", "UNSAFE"}:
        return False
    return None


def _normalize_symbol(record: dict[str, Any]) -> str:
    direct = _first(record.get("selected_symbol"), record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if direct:
        text = str(direct).upper()
        if "BANKNIFTY" in text:
            return "BANKNIFTY"
        if "NIFTY" in text:
            return "NIFTY"
        return text
    blob = " ".join(str(record.get(k, "")) for k in ("trade_id", "decision_id", "message", "reason", "tradingsymbol", "leg_summary"))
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
    return [row for row in normalized if not _normalize_symbol(row) or _normalize_symbol(row) == target]


def _time_key(row: dict[str, Any]) -> str:
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("entry_time"), row.get("exit_time"), row.get("event_time"), default=""))


def _latest(rows: Iterable[dict[str, Any]] | None) -> dict[str, Any]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    if not normalized:
        return {}
    return sorted(normalized, key=_time_key)[-1]


def _status_closed(value: Any) -> bool:
    text = str(value or "").upper()
    return any(x in text for x in ("CLOSED", "EXITED", "BOOKED", "COMPLETE", "TARGET_HIT", "SL_HIT"))


def _status_open(value: Any) -> bool:
    text = str(value or "").upper()
    return any(x in text for x in ("OPEN", "RUNNING", "ACTIVE", "PAPER_OPEN", "LIVE_OPEN")) and not _status_closed(text)


def _row_id(row: dict[str, Any]) -> str:
    return str(_first(row.get("trade_id"), row.get("decision_id"), row.get("order_id"), row.get("broker_order_id"), default=""))


def _by_id(rows: Iterable[dict[str, Any]] | None) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        key = _row_id(row)
        if key:
            out.setdefault(key, []).append(row)
    return out


def _find_related(index: dict[str, list[dict[str, Any]]], *ids: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[int] = set()
    for value in ids:
        key = str(value or "")
        if not key:
            continue
        for row in index.get(key, []):
            if id(row) not in seen:
                out.append(row); seen.add(id(row))
    return out


def _blob(*rows: dict[str, Any]) -> str:
    return " ".join(str(r) for r in rows if isinstance(r, dict)).upper()


def classify_loss_reason(row: dict[str, Any], related: Iterable[dict[str, Any]] | None = None) -> str:
    """Classify the primary post-trade loss reason from published evidence only."""
    related_rows = [r for r in (related or []) if isinstance(r, dict)]
    text = _blob(row, *related_rows)
    direct = str(_first(row.get("primary_loss_reason"), row.get("loss_reason"), row.get("root_cause_category"), default="")).upper()
    for code in LOSS_REASON_CODES:
        if code != "UNKNOWN" and code in direct:
            return code
    if any(x in text for x in ("FILL_UNVERIFIED", "FILL VERIFIED': 'NO", "FILL_VERIFIED': 'NO", "FILL_VERIFIED\": \"NO", "UNVERIFIED FILL")):
        return "FILL_UNVERIFIED"
    if any(x in text for x in ("PROTECTION_MISSING", "PROTECTION STATUS': 'MISSING", "PROTECTION_STATUS': 'MISSING", "SL_VERIFIED': 'NO", "TARGET_VERIFIED': 'NO")):
        return "PROTECTION_MISSING"
    if any(x in text for x in ("BROKER_DESYNC", "POSITION_MISMATCH", "BROKER SYNC", "DESYNC")):
        return "BROKER_DESYNC"
    if any(x in text for x in ("SLIPPAGE_BREACH", "WIDE_SPREAD", "BID_ASK", "WIDE SPREAD", "EXECUTION_SLIPPAGE")):
        return "WIDE_SPREAD_SLIPPAGE"
    if any(x in text for x in ("PREMIUM_DECAY", "THETA_BURN", "THETA DECAY", "PREMIUM COLLAPSE", "SAME_DAY_EXPIRY")):
        return "PREMIUM_DECAY"
    if any(x in text for x in ("IV_CRUSH", "VOL_CRUSH", "IV CRUSH")):
        return "IV_CRUSH"
    if any(x in text for x in ("LATE_ENTRY", "TREND_MATURE", "CHASED", "ENTRY DELAY")):
        return "LATE_ENTRY"
    if any(x in text for x in ("EXIT_DELAY", "HOLD_OR_WAIT", "EXIT DELAY", "SPREAD_COLLAPSE_EXIT_REQUIRED")):
        return "EXIT_DELAY"
    if any(x in text for x in ("DATA_UNSAFE", "DATA_MISSING", "STALE", "LOW_DATA_QUALITY", "PNL_NOT_TRUSTED")):
        return "DATA_QUALITY"
    if any(x in text for x in ("OVERTRADING", "REVENGE", "LOSS_STREAK")):
        return "OVERTRADING"
    if any(x in text for x in ("RULE_VIOLATION", "POLICY_BREACH", "MANUAL_OVERRIDE")):
        return "RULE_VIOLATION"
    if any(x in text for x in ("STRATEGY_MISMATCH", "UNSUITABLE_STRATEGY", "WRONG_STRATEGY")):
        return "STRATEGY_MISMATCH"
    if any(x in text for x in ("DIRECTION_WRONG", "WRONG_DIRECTION", "TREND_REVERSED")):
        return "DIRECTION_WRONG"
    return "UNKNOWN"


def classify_improvement_action(row: dict[str, Any], loss_reason: str, related: Iterable[dict[str, Any]] | None = None) -> str:
    related_rows = [r for r in (related or []) if isinstance(r, dict)]
    text = _blob(row, *related_rows)
    expiry = str(_first(row.get("expiry"), row.get("expiry_date"), default=""))[:10]
    entry = str(_first(row.get("entry_time"), row.get("timestamp"), row.get("created_at"), default=""))[:10]
    same_day_expiry = bool(expiry and entry and expiry == entry)
    if same_day_expiry and loss_reason in {"PREMIUM_DECAY", "IV_CRUSH"}:
        return "BLOCK_SAME_DAY_EXPIRY"
    if loss_reason in {"PROTECTION_MISSING", "EXIT_DELAY"} or "SPREAD_COLLAPSE" in text or "MISSING_SL" in text:
        return "FORCE_SPREAD_VALUE_SL"
    if loss_reason == "FILL_UNVERIFIED":
        return "REQUIRE_PROTECTION_VERIFIED"
    if loss_reason == "WIDE_SPREAD_SLIPPAGE":
        return "REQUIRE_BETTER_BID_ASK"
    if loss_reason in {"LATE_ENTRY", "DIRECTION_WRONG"}:
        return "WAIT_FOR_PULLBACK"
    if loss_reason == "STRATEGY_MISMATCH":
        return "REQUIRE_STRONGER_MTF"
    if loss_reason in {"OVERTRADING", "RULE_VIOLATION"}:
        return "COOL_DOWN"
    if loss_reason in {"DATA_QUALITY", "BROKER_DESYNC", "UNKNOWN"}:
        return "REVIEW_MANUALLY"
    if loss_reason in {"PREMIUM_DECAY", "IV_CRUSH"}:
        return "REDUCE_SIZE"
    return "NO_CHANGE_REQUIRED"


@dataclass(frozen=True)
class TradeReviewRow:
    trade_id: str = ""
    decision_id: str = ""
    symbol: str = ""
    mode: str = ""
    strategy: str = ""
    status: str = "UNKNOWN"
    pnl_state: str = "UNKNOWN"
    entry_time: str = ""
    exit_time: str = ""
    entry_price_or_spread: Any = ""
    exit_price_or_spread: Any = ""
    gross_pnl: Any = ""
    net_pnl: Any = ""
    rr_planned: Any = ""
    rr_actual: Any = ""
    entry_quality: str = "UNKNOWN"
    exit_quality: str = "UNKNOWN"
    execution_quality: str = "UNKNOWN"
    option_premium_decay_status: str = "UNKNOWN"
    theta_risk_status: str = "UNKNOWN"
    iv_crush_status: str = "UNKNOWN"
    slippage_status: str = "UNKNOWN"
    protection_status: str = "UNKNOWN"
    fill_verified: Any = "UNKNOWN"
    broker_synced: Any = "UNKNOWN"
    replay_truth_mode: str = "UNKNOWN"
    primary_loss_reason: str = "UNKNOWN"
    secondary_loss_reasons: list[str] = field(default_factory=list)
    root_cause_category: str = "UNKNOWN"
    improvement_action: str = "REVIEW_MANUALLY"
    next_time_rule: str = "Review published decision/execution/position truth before repeating this setup."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class TradeReviewJournalDataContract:
    selected_symbol: str = "ALL"
    mode: str = ""
    start: str = ""
    end: str = ""
    summary: dict[str, Any] = field(default_factory=dict)
    review_rows: list[dict[str, Any]] = field(default_factory=list)
    loss_reason_rows: list[dict[str, Any]] = field(default_factory=list)
    improvement_action_rows: list[dict[str, Any]] = field(default_factory=list)
    open_unrealized_rows: list[dict[str, Any]] = field(default_factory=list)
    booked_closed_rows: list[dict[str, Any]] = field(default_factory=list)
    execution_issue_rows: list[dict[str, Any]] = field(default_factory=list)
    premium_decay_rows: list[dict[str, Any]] = field(default_factory=list)
    exit_quality_rows: list[dict[str, Any]] = field(default_factory=list)
    strategy_quality_rows: list[dict[str, Any]] = field(default_factory=list)
    replay_truth_rows: list[dict[str, Any]] = field(default_factory=list)
    data_truth_status: str = "DATA_MISSING"
    empty_state: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=lambda: dict(SAFETY_CONTRACT))
    last_refresh_timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class TradeReviewJournalBuilder:
    """Build post-trade review journal from already-published rows only."""

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        mode: str | None = None,
        start: str | None = None,
        end: str | None = None,
        open_trades: Iterable[dict[str, Any]] | None = None,
        closed_trades: Iterable[dict[str, Any]] | None = None,
        trade_lifecycle: Iterable[dict[str, Any]] | None = None,
        decision_truth: Iterable[dict[str, Any]] | None = None,
        loss_attribution: Iterable[dict[str, Any]] | None = None,
        execution_truth: dict[str, Any] | Iterable[dict[str, Any]] | None = None,
        position_risk: dict[str, Any] | Iterable[dict[str, Any]] | None = None,
        strategy_scenario: dict[str, Any] | Iterable[dict[str, Any]] | None = None,
        backtest_replay_trust: dict[str, Any] | Iterable[dict[str, Any]] | None = None,
        option_chain_pro: dict[str, Any] | Iterable[dict[str, Any]] | None = None,
        capital_rows: Iterable[dict[str, Any]] | None = None,
        alerts: Iterable[dict[str, Any]] | None = None,
    ) -> TradeReviewJournalDataContract:
        symbol = str(selected_symbol or "ALL").upper()
        open_rows = _for_symbol(open_trades, symbol)
        closed_rows = _for_symbol(closed_trades, symbol)
        lifecycle_rows = _for_symbol(trade_lifecycle, symbol)
        decision_rows = _for_symbol(decision_truth, symbol)
        loss_rows = _for_symbol(loss_attribution, symbol)
        capital = _for_symbol(capital_rows, symbol)
        alert_rows = _for_symbol(alerts, symbol)

        def _extract(obj: Any, *keys: str) -> list[dict[str, Any]]:
            if isinstance(obj, dict):
                out: list[dict[str, Any]] = []
                for k in keys:
                    value = obj.get(k)
                    if isinstance(value, list):
                        out.extend([dict(x) for x in value if isinstance(x, dict)])
                if not out and all(isinstance(x, dict) for x in obj.values() if isinstance(x, dict)):
                    out.extend([dict(x) for x in obj.values() if isinstance(x, dict)])
                return _for_symbol(out, symbol)
            return _for_symbol(obj, symbol)

        execution_rows = _extract(execution_truth, "rows", "execution_rows", "order_lifecycle_rows", "truth_rows")
        position_rows = _extract(position_risk, "position_rows", "rows", "risk_rows")
        scenario_rows = _extract(strategy_scenario, "scenario_matrix", "payoff_points", "strategy_rows")
        replay_rows = _extract(backtest_replay_trust, "trust_warning_rows", "decision_journey_rows", "replay_timeline_rows", "summary_rows")
        option_rows = _extract(option_chain_pro, "rows", "rejection_warnings", "summary_rows")
        related_index = _by_id(lifecycle_rows + decision_rows + loss_rows + execution_rows + position_rows + scenario_rows + replay_rows + option_rows + capital + alert_rows)

        base_rows = list(open_rows) + list(closed_rows)
        if not base_rows:
            # When trade rows are missing, use position/execution rows as read-only evidence only.
            base_rows = position_rows + execution_rows

        review: list[dict[str, Any]] = []
        for row in base_rows:
            tid = str(_first(row.get("trade_id"), row.get("order_id"), row.get("broker_order_id"), default=""))
            did = str(_first(row.get("decision_id"), default=""))
            related = _find_related(related_index, tid, did)
            rel_latest = _latest(related)
            status = str(_first(row.get("status"), row.get("trade_status"), row.get("order_state"), row.get("execution_truth_status"), default="UNKNOWN"))
            closed = _status_closed(status) or row in closed_rows or bool(_first(row.get("exit_time"), row.get("exit_price"), row.get("exit_spread_value"), default=""))
            open_ = _status_open(status) or row in open_rows
            pnl_state = "BOOKED_CLOSED" if closed else "OPEN_UNREALIZED" if open_ else str(_first(row.get("pnl_state"), default="UNKNOWN"))
            primary = classify_loss_reason(row, related)
            action = classify_improvement_action(row, primary, related)
            secondary = []
            for candidate in ("PREMIUM_DECAY", "IV_CRUSH", "WIDE_SPREAD_SLIPPAGE", "PROTECTION_MISSING", "FILL_UNVERIFIED", "DATA_QUALITY"):
                if candidate != primary and candidate == classify_loss_reason({"primary_loss_reason": candidate}, [row] + related):
                    secondary.append(candidate)
            review_row = TradeReviewRow(
                trade_id=tid,
                decision_id=did,
                symbol=_normalize_symbol(row) or _normalize_symbol(rel_latest) or symbol,
                mode=str(_first(row.get("mode"), row.get("execution_mode"), mode, default="")),
                strategy=str(_first(row.get("strategy"), row.get("selected_strategy"), rel_latest.get("strategy"), rel_latest.get("selected_strategy"), default="UNKNOWN")),
                status=status,
                pnl_state=pnl_state,
                entry_time=str(_first(row.get("entry_time"), row.get("timestamp"), rel_latest.get("entry_time"), default="")),
                exit_time=str(_first(row.get("exit_time"), row.get("closed_at"), rel_latest.get("exit_time"), default="")),
                entry_price_or_spread=_first(row.get("entry_spread_value"), row.get("entry_price"), row.get("expected_price"), rel_latest.get("entry_spread_value"), default=""),
                exit_price_or_spread=_first(row.get("exit_spread_value"), row.get("exit_price"), row.get("average_fill_price"), rel_latest.get("exit_spread_value"), default=""),
                gross_pnl=_first(row.get("gross_pnl"), row.get("pnl"), row.get("unrealized_pnl"), rel_latest.get("gross_pnl"), default=""),
                net_pnl=_first(row.get("net_pnl"), row.get("net_pnl_after_charges"), row.get("unrealized_pnl"), rel_latest.get("net_pnl"), default=""),
                rr_planned=_first(row.get("rr_planned"), row.get("rr_ratio"), row.get("risk_reward"), default=""),
                rr_actual=_first(row.get("rr_actual"), row.get("actual_rr"), default=""),
                entry_quality=str(_first(row.get("entry_quality"), rel_latest.get("entry_quality"), default="UNKNOWN")),
                exit_quality=str(_first(row.get("exit_quality"), rel_latest.get("exit_quality"), default="UNKNOWN")),
                execution_quality=str(_first(row.get("execution_quality"), rel_latest.get("execution_truth_status"), rel_latest.get("execution_quality"), default="UNKNOWN")),
                option_premium_decay_status=str(_first(row.get("option_premium_decay_status"), row.get("premium_decay_risk"), rel_latest.get("theta_burn_risk"), default="UNKNOWN")),
                theta_risk_status=str(_first(row.get("theta_risk_status"), row.get("theta_burn_risk"), rel_latest.get("theta_burn_risk"), default="UNKNOWN")),
                iv_crush_status=str(_first(row.get("iv_crush_status"), row.get("iv_crush_risk"), rel_latest.get("iv_crush_risk"), default="UNKNOWN")),
                slippage_status=str(_first(row.get("slippage_status"), rel_latest.get("slippage_status"), default="UNKNOWN")),
                protection_status=str(_first(row.get("protection_status"), rel_latest.get("protection_status"), default="UNKNOWN")),
                fill_verified=_first(row.get("fill_verified"), rel_latest.get("fill_verified"), default="UNKNOWN"),
                broker_synced=_first(row.get("broker_synced"), row.get("broker_position_synced"), rel_latest.get("broker_position_synced"), default="UNKNOWN"),
                replay_truth_mode=str(_first(row.get("replay_truth_mode"), rel_latest.get("replay_truth_mode"), default="UNKNOWN")),
                primary_loss_reason=primary,
                secondary_loss_reasons=secondary,
                root_cause_category=primary,
                improvement_action=action,
                next_time_rule=_next_time_rule(action),
            ).to_dict()
            review.append(review_row)

        booked = [r for r in review if r.get("pnl_state") == "BOOKED_CLOSED"]
        open_unrealized = [r for r in review if r.get("pnl_state") == "OPEN_UNREALIZED"]
        loss_reason_rows = _aggregate(review, "primary_loss_reason")
        improvement_rows = _aggregate(review, "improvement_action")
        execution_issue_rows = [r for r in review if r.get("primary_loss_reason") in {"WIDE_SPREAD_SLIPPAGE", "PROTECTION_MISSING", "FILL_UNVERIFIED", "BROKER_DESYNC"}]
        premium_decay_rows = [r for r in review if r.get("primary_loss_reason") in {"PREMIUM_DECAY", "IV_CRUSH"} or str(r.get("option_premium_decay_status", "")).upper() in {"HIGH", "PREMIUM_DECAY", "THETA_BURN_RISK"}]
        exit_quality_rows = [r for r in review if r.get("exit_quality") != "UNKNOWN" or r.get("primary_loss_reason") in {"EXIT_DELAY", "PROTECTION_MISSING"}]
        strategy_quality_rows = [r for r in review if r.get("strategy") not in {"", "UNKNOWN"}]
        replay_truth_rows = [r for r in replay_rows if isinstance(r, dict)][:500]
        gross_total = sum(_safe_float(r.get("gross_pnl"), 0.0) or 0.0 for r in booked)
        net_total = sum(_safe_float(r.get("net_pnl"), 0.0) or 0.0 for r in booked)
        unrealized_total = sum(_safe_float(r.get("net_pnl"), 0.0) or 0.0 for r in open_unrealized)
        empty = not bool(review)
        return TradeReviewJournalDataContract(
            selected_symbol=symbol,
            mode=str(mode or ""),
            start=str(start or ""),
            end=str(end or ""),
            summary={
                "total_review_rows": len(review),
                "booked_closed_count": len(booked),
                "open_unrealized_count": len(open_unrealized),
                "gross_booked_pnl": round(gross_total, 2),
                "net_booked_pnl": round(net_total, 2),
                "open_unrealized_pnl": round(unrealized_total, 2),
                "top_loss_reason": loss_reason_rows[0]["classification"] if loss_reason_rows else "UNKNOWN",
                "top_improvement_action": improvement_rows[0]["classification"] if improvement_rows else "REVIEW_MANUALLY",
            },
            review_rows=review[:1000],
            loss_reason_rows=loss_reason_rows,
            improvement_action_rows=improvement_rows,
            open_unrealized_rows=open_unrealized[:500],
            booked_closed_rows=booked[:500],
            execution_issue_rows=execution_issue_rows[:500],
            premium_decay_rows=premium_decay_rows[:500],
            exit_quality_rows=exit_quality_rows[:500],
            strategy_quality_rows=strategy_quality_rows[:500],
            replay_truth_rows=replay_truth_rows,
            data_truth_status="DATA_MISSING" if empty else "PUBLISHED_TRADE_REVIEW_ROWS",
            empty_state={
                "is_empty": empty,
                "message": "No published trade/execution/position rows found for review." if empty else "Trade review rows available from published evidence.",
                "fake_rows": False,
                "next_action": "Run paper/live session or backtest replay to publish trade review source rows." if empty else "Review loss reasons and improvement actions before repeating setups.",
            },
            drilldown_links=[
                {"label": "Execution Truth", "page_id": "executiontruth", "description": "Order/fill/protection truth."},
                {"label": "Position Risk Monitor", "page_id": "positionrisk", "description": "Open position risk and exit truth."},
                {"label": "Backtest Replay Trust", "page_id": "backtestreplaytrust", "description": "Replay premium/proxy trust context."},
                {"label": "Alert Center", "page_id": "alertcenter", "description": "Critical alerts, siren and notification context."},
                {"label": "Decision Truth Journey", "page_id": "decisiontruth", "description": "Original approval/rejection journey."},
            ],
            safety_contract=dict(SAFETY_CONTRACT),
            last_refresh_timestamp=_now_iso(),
        )


def _aggregate(rows: list[dict[str, Any]], key: str) -> list[dict[str, Any]]:
    counts: dict[str, int] = {}
    examples: dict[str, str] = {}
    for row in rows:
        value = str(row.get(key) or "UNKNOWN")
        counts[value] = counts.get(value, 0) + 1
        examples.setdefault(value, str(row.get("trade_id") or row.get("decision_id") or ""))
    return [
        {"classification": k, "count": v, "example_trade_id": examples.get(k, "")}
        for k, v in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    ]


def _next_time_rule(action: str) -> str:
    return {
        "BLOCK_SAME_PATTERN": "Do not repeat the same setup until the market/regime evidence changes.",
        "WAIT_FOR_PULLBACK": "Wait for pullback/retest instead of chasing mature movement.",
        "REQUIRE_STRONGER_MTF": "Require stronger multi-timeframe confirmation before strategy selection.",
        "REQUIRE_BETTER_BID_ASK": "Reject wide-spread/low-depth strikes before entry.",
        "BLOCK_SAME_DAY_EXPIRY": "Block or sharply reduce same-day expiry trades when premium decay risk is high.",
        "FORCE_SPREAD_VALUE_SL": "Use spread-value stop and do not HOLD when spread collapses.",
        "REQUIRE_PROTECTION_VERIFIED": "Do not allow new risk while fill/protection verification is missing.",
        "REDUCE_SIZE": "Reduce size under premium/IV risk and wait for better confirmation.",
        "COOL_DOWN": "Apply cooldown after loss streak or rule violation.",
        "REVIEW_MANUALLY": "Manual review required because published evidence is incomplete or unsafe.",
        "NO_CHANGE_REQUIRED": "No new rule required from current published evidence.",
    }.get(action, "Review manually before next similar setup.")


def build_trade_review_journal(**kwargs: Any) -> TradeReviewJournalDataContract:
    return TradeReviewJournalBuilder().build(**kwargs)
