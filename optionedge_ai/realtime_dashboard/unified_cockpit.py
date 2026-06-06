"""Unified Daily Trading Cockpit data contract and builder.

Phase 12 dashboard-only aggregation. This module reads already-published
snapshot/log payloads supplied by RealtimeDashboardDataService and never calls
broker/Kite/Telegram/order APIs or the decision pipeline.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable


def _now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _first(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, "", "None", "null", [], {}):
            return value
    return default


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _latest(rows: Iterable[dict[str, Any]] | None) -> dict[str, Any]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    if not normalized:
        return {}

    def key(row: dict[str, Any]) -> str:
        return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("entry_time"), row.get("event_time"), default=""))

    return sorted(normalized, key=key)[-1]


def _record_instrument(record: dict[str, Any]) -> str:
    value = _first(record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if value:
        return str(value).upper()
    blob = " ".join(str(record.get(k, "")) for k in ("message", "trade_id", "decision_id", "reason"))
    up = blob.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return ""


def _for_symbol(rows: Iterable[dict[str, Any]] | None, symbol: str | None) -> list[dict[str, Any]]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    if not symbol or str(symbol).upper() in {"ALL", ""}:
        return normalized
    target = str(symbol).upper()
    filtered = [r for r in normalized if not _record_instrument(r) or _record_instrument(r) == target]
    return filtered


def _status_badge_state(value: Any) -> str:
    upper = str(value or "").upper()
    if upper in {"APPROVED", "TRADE", "TRADE_WORTHY", "RUNNING", "REAL", "PASS", "SAFE", "HOLD_SAFE", "SYNCED", "OK", "PAPER", "LIVE"}:
        return "PASS"
    if upper in {"WAIT", "WAITING", "NO_TRADE", "RUNTIME_OFF", "PAUSED", "PARTIAL", "PROXY", "WARN", "WARNING", "PENDING", "DATA_MISSING"}:
        return "WARN"
    if upper in {"EXIT", "UNSAFE", "DATA_UNSAFE", "FAILED", "FAIL", "REJECTED", "BLOCKED", "BREACH", "CRITICAL"}:
        return "FAIL"
    return "INFO"


@dataclass(frozen=True)
class CockpitCard:
    card_id: str
    title: str
    value: str
    status: str = "INFO"
    detail: str = ""
    next_action: str = ""
    drilldown_page: str = ""

    def to_dict(self) -> dict[str, str]:
        return {
            "card_id": self.card_id,
            "title": self.title,
            "value": self.value,
            "status": self.status,
            "detail": self.detail,
            "next_action": self.next_action,
            "drilldown_page": self.drilldown_page,
        }


@dataclass(frozen=True)
class UnifiedDailyCockpitDataContract:
    selected_symbol: str
    market_state: dict[str, Any]
    data_truth: dict[str, Any]
    broker_truth: dict[str, Any]
    runtime_status: dict[str, Any]
    current_position_summary: dict[str, Any]
    open_trade_summary: dict[str, Any]
    latest_decision_truth: dict[str, Any]
    final_decision: str
    why: str
    next_action: str
    risk_status: dict[str, Any]
    capital_status: dict[str, Any]
    alert_status: dict[str, Any]
    backtest_truth_mode: str
    decision_latency_status: dict[str, Any]
    last_refresh_timestamp: str
    action_banner: dict[str, Any]
    critical_cards: list[dict[str, Any]] = field(default_factory=list)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    empty_state: dict[str, Any] = field(default_factory=dict)
    safety_contract: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_symbol": self.selected_symbol,
            "market_state": self.market_state,
            "data_truth": self.data_truth,
            "broker_truth": self.broker_truth,
            "runtime_status": self.runtime_status,
            "current_position_summary": self.current_position_summary,
            "open_trade_summary": self.open_trade_summary,
            "latest_decision_truth": self.latest_decision_truth,
            "final_decision": self.final_decision,
            "why": self.why,
            "next_action": self.next_action,
            "risk_status": self.risk_status,
            "capital_status": self.capital_status,
            "alert_status": self.alert_status,
            "backtest_truth_mode": self.backtest_truth_mode,
            "decision_latency_status": self.decision_latency_status,
            "last_refresh_timestamp": self.last_refresh_timestamp,
            "action_banner": self.action_banner,
            "critical_cards": self.critical_cards,
            "drilldown_links": self.drilldown_links,
            "empty_state": self.empty_state,
            "safety_contract": self.safety_contract,
        }


DRILLDOWN_LINKS: tuple[tuple[str, str, str], ...] = (
    ("Decision Truth Journey", "decisiontruth", "View full approval/reject/wait evidence."),
    ("Execution Truth / Order Blotter", "executiontruth", "Inspect order lifecycle, fill/protection/broker sync and slippage truth."),
    ("Position Risk Monitor", "positionrisk", "Review open position risk, payoff profile, Greeks, protection and exit triggers."),
    ("Runtime Control Panel", "runtimecontrol", "Inspect runtime/session binding and shutdown state."),
    ("Config Governance", "configgovernance", "Review protected config requests and admin approval flow."),
    ("User Rights", "userrights", "Admin RBAC and session governance."),
    ("Option Chain Pro", "optionchainpro", "Inspect live option-chain truth, CE/PE ladder, Greeks, OI and strike tradeability."),
    ("Strategy Payoff + Scenario Matrix", "strategyscenario", "Evaluate payoff, max profit/loss, breakeven and price/time/IV scenarios."),
    ("Backtest Replay Trust", "backtestreplaytrust", "Verify real option premium replay, proxy/partial data warnings and replay data quality."),
    ("Trade Review Journal", "tradereviewjournal", "Review booked/unrealized trades, loss reasons and improvement actions."),
    ("Position Control", "positioncontrol", "Check active position and protection state."),
    ("Exit Intelligence", "exit", "Review spread-value exit truth and next exit action."),
    ("Backtest Replay Pro", "backtestreplay", "Replay decision/trade journey."),
    ("Data Truth Monitor", "datatruth", "Inspect freshness and source reliability."),
    ("Broker Truth Monitor", "brokertruth", "Inspect broker sync/protection/fill truth."),
    ("Capital Safety", "capital", "Review capital/risk utilization."),
    ("Alert Center / Siren Intelligence", "alertcenter", "Review critical alerts, siren and Telegram eligibility."),
    ("Dashboard User Guide / UAT Checklist", "dashboardguide", "Follow daily workflow, status legend, safe actions and UAT checklist."),
    ("Production Readiness / Freeze Report", "productionreadiness", "Review final page inventory, safety matrix, regression and freeze readiness."),
)


def build_unified_daily_cockpit(
    *,
    selected_symbol: str | None,
    mode: str | None,
    decisions: list[dict[str, Any]] | None,
    candidates: list[dict[str, Any]] | None,
    alerts: list[dict[str, Any]] | None,
    open_positions: list[dict[str, Any]] | None,
    trades: list[dict[str, Any]] | None,
    market_predictions: list[dict[str, Any]] | None,
    chart_events: list[dict[str, Any]] | None,
    backtest_reports: list[dict[str, Any]] | None,
    readiness_checks: list[dict[str, Any]] | None,
    capital_events: list[dict[str, Any]] | None,
    kpis: dict[str, Any] | None,
    data: dict[str, list[dict[str, Any]]] | None,
) -> UnifiedDailyCockpitDataContract:
    """Build a one-page action summary from already-loaded dashboard rows."""

    symbol = str(selected_symbol or "ALL").upper()
    data = data or {}
    kpis = kpis or {}
    decisions_s = _for_symbol(decisions, symbol)
    candidates_s = _for_symbol(candidates, symbol)
    alerts_s = _for_symbol(alerts, symbol)
    positions_s = _for_symbol(open_positions, symbol)
    trades_s = _for_symbol(trades, symbol)
    predictions_s = _for_symbol(market_predictions, symbol)
    chart_s = _for_symbol(chart_events, symbol)
    backtests_s = _for_symbol(backtest_reports, symbol)
    capital_s = _for_symbol(capital_events, symbol)

    latest_decision = _latest(decisions_s) or _latest(data.get("strategy_decision_truth")) or _latest(data.get("decision_truth"))
    latest_candidate = _latest(candidates_s)
    latest_alert = _latest(alerts_s)
    latest_position = _latest(positions_s)
    latest_prediction = _latest(predictions_s)
    latest_chart = _latest(chart_s)
    latest_backtest = _latest(backtests_s)
    latest_capital = _latest(capital_s)
    latest_runtime = _latest(data.get("runtime_bindings")) or _latest(data.get("runtime_control"))

    source = latest_decision or latest_candidate or {}
    raw_final = str(_first(
        source.get("final_decision"), source.get("final_action"), source.get("status"), source.get("decision"), default=""
    )).upper()
    runtime_status_value = str(_first(latest_runtime.get("runtime_status"), latest_runtime.get("status"), default="NOT_BOUND")).upper()
    if raw_final in {"APPROVED", "TRADE_APPROVED", "BUY", "SELL"}:
        final_state = "TRADE"
    elif raw_final in {"EXIT", "EXIT_REQUIRED", "EXIT_SPREAD_STOP", "EXIT_CRITICAL_COLLAPSE"}:
        final_state = "EXIT"
    elif raw_final in {"DATA_UNSAFE", "UNSAFE", "BLOCKED"}:
        final_state = "UNSAFE"
    elif raw_final in {"NO_TRADE", "REJECTED", "REJECT"}:
        final_state = "NO_TRADE"
    elif raw_final in {"WAIT", "WAITING", "HOLD", "WAIT_FOR_PULLBACK", "WAIT_FOR_BREAKOUT_RETEST"}:
        final_state = "WAIT"
    elif runtime_status_value in {"NOT_BOUND", "STOPPED", "DISABLED"} and not source:
        final_state = "RUNTIME_OFF"
    else:
        final_state = "DATA_MISSING" if not source else "WAIT"

    why = str(_first(
        source.get("why"), source.get("reason"), source.get("human_explanation"), source.get("professional_summary"),
        source.get("primary_reject_reason"), source.get("rejection_stage"), default="No published decision reason found yet."
    ))
    next_action = str(_first(
        source.get("next_action"), latest_alert.get("next_action"), default=("Start runtime/market scan and wait for the first published decision snapshot." if final_state in {"RUNTIME_OFF", "DATA_MISSING"} else "Review drilldowns before taking manual action.")
    ))
    market_view = str(_first(
        source.get("market_view"), latest_prediction.get("market_move_bias"), latest_prediction.get("next_candle_bias"), latest_chart.get("final_direction"), source.get("final_direction"), default="UNKNOWN"
    )).upper()
    tradable = str(_first(source.get("tradable_opportunity_status"), latest_candidate.get("tradable_opportunity_status"), default="UNKNOWN"))
    strategy = str(_first(source.get("selected_strategy"), source.get("strategy"), latest_candidate.get("selected_strategy"), latest_candidate.get("strategy"), default="WAIT_FOR_SETUP"))
    data_truth_value = str(_first(source.get("data_truth_status"), source.get("pricing_truth_status"), _latest(readiness_checks).get("status"), default="UNKNOWN")).upper()
    broker_truth_value = str(_first(source.get("broker_truth_status"), latest_position.get("broker_truth_status"), latest_position.get("fill_verification_status"), latest_position.get("fill_verified"), default="UNKNOWN")).upper()
    risk_value = str(_first(source.get("risk_status"), source.get("premium_risk_status"), source.get("theta_risk_status"), source.get("exit_truth_state"), default="UNKNOWN")).upper()
    backtest_mode = str(_first(source.get("backtest_truth_mode"), source.get("backtest_mode"), latest_backtest.get("backtest_mode"), default="UNKNOWN"))
    latency_status = str(_first(source.get("sla_status"), source.get("decision_latency_sla"), source.get("decision_latency_status"), default="UNKNOWN"))

    entry_spread = _safe_float(_first(latest_position.get("entry_spread_value"), latest_position.get("entry_price"), default=0.0))
    current_spread = _safe_float(_first(latest_position.get("current_spread_value"), latest_position.get("current_price"), default=0.0))
    pnl = _safe_float(_first(latest_position.get("net_pnl"), latest_position.get("gross_pnl"), latest_position.get("current_pnl"), default=0.0))
    position_status = str(_first(latest_position.get("status"), latest_position.get("system_status"), default=("NO_OPEN_POSITION" if not positions_s else "OPEN"))).upper()

    market_state = {
        "market_view": market_view,
        "regime": _first(source.get("regime"), source.get("primary_regime"), latest_prediction.get("trend_day_type"), default="UNKNOWN"),
        "tradable_opportunity_status": tradable,
        "strategy": strategy,
        "timestamp": _first(source.get("timestamp"), source.get("logged_at"), latest_prediction.get("timestamp"), default=""),
    }
    data_truth = {"status": data_truth_value, "source": "published snapshots", "warning": "Dashboard does not fetch broker/Kite directly."}
    broker_truth = {"status": broker_truth_value, "fill_verified": _first(latest_position.get("fill_verified"), latest_position.get("fill_verification_status"), default="UNKNOWN"), "protection_status": _first(latest_position.get("protection_status"), default="UNKNOWN")}
    runtime_status = {
        "status": runtime_status_value,
        "runtime_bound": bool(latest_runtime.get("runtime_session_id") or latest_runtime.get("auth_session_id")),
        "runtime_session_id": _first(latest_runtime.get("runtime_session_id"), default=""),
        "trading_mode": _first(latest_runtime.get("trading_mode"), default=mode or ""),
        "developer_flow_preserved": _first(latest_runtime.get("developer_flow_preserved"), default=True),
    }
    position_summary = {
        "status": position_status,
        "trade_id": _first(latest_position.get("trade_id"), default=""),
        "strategy": _first(latest_position.get("strategy"), latest_position.get("selected_strategy"), default=""),
        "entry_spread_value": entry_spread or "",
        "current_spread_value": current_spread or "",
        "unrealized_pnl": pnl,
        "protection_status": broker_truth["protection_status"],
    }
    open_trade_summary = {"open_trades": len(positions_s), "latest_trade_id": position_summary["trade_id"], "pnl_state": "OPEN_UNREALIZED" if positions_s else "NO_OPEN_POSITION"}
    risk_status = {"status": risk_value, "risk_health_score": _first(kpis.get("risk_health_score"), default=""), "daily_risk": _first(latest_capital.get("daily_risk"), default="")}
    capital_status = {"available_capital": _first(kpis.get("available_capital"), kpis.get("effective_available_capital"), default=""), "used_capital": _first(kpis.get("used_capital"), default=""), "blocked_capital": _first(kpis.get("blocked_capital"), default="")}
    alert_severity = str(_first(latest_alert.get("severity"), latest_alert.get("category"), default=("NO_ALERTS" if not alerts_s else "INFO"))).upper()
    alert_status = {"status": alert_severity, "latest_message": _first(latest_alert.get("message"), latest_alert.get("reason"), default="No active alert in selected payload.")}
    latency = {"status": latency_status, "slowest_stage": _first(source.get("slowest_stage"), source.get("decision_latency_slowest_stage"), default="UNKNOWN"), "total_decision_ms": _first(source.get("total_decision_ms"), default="")}

    cards = [
        CockpitCard("market", "Market State", market_view, _status_badge_state(market_view), f"Regime: {market_state['regime']}", "Check Decision Truth", "decisiontruth"),
        CockpitCard("tradable", "Tradable Opportunity", tradable, _status_badge_state(tradable), "Direction is separated from tradability.", next_action, "decisiontruth"),
        CockpitCard("strategy", "Strategy / Setup", strategy, _status_badge_state(final_state), f"Final state: {final_state}", "Review construction truth", "decisiontruth"),
        CockpitCard("position", "Active Position", position_status, _status_badge_state(position_status), f"Open trades: {len(positions_s)}", "Open Position Control", "positioncontrol"),
        CockpitCard("riskcapital", "Risk & Capital", risk_value, _status_badge_state(risk_value), f"Available: {capital_status['available_capital']}", "Open Capital Safety", "capital"),
        CockpitCard("truth", "Data/Broker Truth", f"{data_truth_value} / {broker_truth_value}", _status_badge_state(data_truth_value if data_truth_value != "UNKNOWN" else broker_truth_value), "Source truth shown on high-stakes cards.", "Open Data Truth", "datatruth"),
        CockpitCard("runtime", "Runtime Health", runtime_status_value, _status_badge_state(runtime_status_value), "Auth/runtime binding status.", "Open Runtime Control", "runtimecontrol"),
        CockpitCard("alerts", "Alerts / Safety", alert_severity, _status_badge_state(alert_severity), str(alert_status["latest_message"])[:160], "Open Alerts Center", "alerts"),
        CockpitCard("backtest", "Backtest Truth", backtest_mode, _status_badge_state(backtest_mode), "Proxy/partial/real mode must stay visible.", "Open Backtest Replay", "backtestreplay"),
        CockpitCard("latency", "Latency", latency_status, _status_badge_state(latency_status), f"Slowest: {latency['slowest_stage']}", "Open latency details", "decisiontruth"),
    ]

    empty_state = {
        "is_empty": not bool(source),
        "safe_state": final_state if final_state in {"RUNTIME_OFF", "DATA_MISSING"} else "WAIT",
        "missing_data": [] if source else ["latest_decision_truth", "strategy_decision_truth", "decision_summary"],
        "how_generated": "Start PAPER market scan/runtime and wait for one scan cycle to publish decision truth snapshots.",
        "user_action": "Use Runtime Control Panel if runtime is not bound; otherwise wait for the next scan.",
        "fake_zeros": False,
    }
    safety_contract = {
        "read_published_snapshots_only": True,
        "broker_kite_call": False,
        "telegram_api_call": False,
        "order_api_call": False,
        "decision_recompute_from_dashboard": False,
        "runtime_start_from_cockpit": False,
        "fake_dummy_values": False,
    }
    action_banner = {
        "final_state": final_state,
        "why": why,
        "next_action": next_action,
        "data_truth": data_truth_value,
        "broker_truth": broker_truth_value,
        "runtime_status": runtime_status_value,
        "risk_status": risk_value,
        "position_status": position_status,
    }
    return UnifiedDailyCockpitDataContract(
        selected_symbol=symbol,
        market_state=market_state,
        data_truth=data_truth,
        broker_truth=broker_truth,
        runtime_status=runtime_status,
        current_position_summary=position_summary,
        open_trade_summary=open_trade_summary,
        latest_decision_truth=source,
        final_decision=final_state,
        why=why,
        next_action=next_action,
        risk_status=risk_status,
        capital_status=capital_status,
        alert_status=alert_status,
        backtest_truth_mode=backtest_mode,
        decision_latency_status=latency,
        last_refresh_timestamp=_now_iso(),
        action_banner=action_banner,
        critical_cards=[card.to_dict() for card in cards],
        drilldown_links=[{"title": t, "page_id": p, "description": d} for t, p, d in DRILLDOWN_LINKS],
        empty_state=empty_state,
        safety_contract=safety_contract,
    )
