"""Strategy Payoff + Scenario Matrix data contract and builder.

Phase 17 dashboard-only aggregation. This module reads already-published
strategy, leg, option-chain, position risk, Greeks/IV and scenario rows supplied
by ``RealtimeDashboardDataService``. It never calls broker/Kite/Telegram APIs,
never places orders and never recomputes trading decisions.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable

PRICE_MOVE_BUCKETS: tuple[float, ...] = (-3.0, -2.0, -1.0, 0.0, 1.0, 2.0, 3.0)
IV_SHIFT_BUCKETS: tuple[float, ...] = (-5.0, 0.0, 5.0)
TIME_SHIFT_BUCKETS: tuple[str, ...] = ("current", "mid_to_expiry", "expiry")
SUPPORTED_STRATEGIES: set[str] = {
    "bull_call_spread",
    "bear_put_spread",
    "bull_put_credit_spread",
    "bear_call_credit_spread",
    "long_call",
    "long_put",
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


def _normalize_strategy(value: Any) -> str:
    return str(value or "").strip().lower().replace(" ", "_").replace("-", "_")


def _record_symbol(record: dict[str, Any]) -> str:
    direct = _first(record.get("selected_symbol"), record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if direct:
        text = str(direct).upper()
        if "BANKNIFTY" in text:
            return "BANKNIFTY"
        if "NIFTY" in text:
            return "NIFTY"
        return text
    blob = " ".join(str(record.get(k, "")) for k in ("trade_id", "decision_id", "tradingsymbol", "message", "leg_summary"))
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
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("entry_time"), row.get("chain_timestamp"), default=""))


def _latest(rows: Iterable[dict[str, Any]] | None) -> dict[str, Any]:
    normalized = [r for r in (rows or []) if isinstance(r, dict)]
    if not normalized:
        return {}
    return sorted(normalized, key=_time_key)[-1]


def _normalize_legs(record: dict[str, Any]) -> list[dict[str, Any]]:
    legs = _first(record.get("legs"), record.get("leg_rows"), record.get("trade_legs"), record.get("leg_summary"), default=[])
    if isinstance(legs, list):
        return [dict(x) for x in legs if isinstance(x, dict)]
    return []


def _leg_side(leg: dict[str, Any]) -> str:
    text = str(_first(leg.get("side"), leg.get("transaction_type"), leg.get("action"), default="")).strip().upper()
    if text in {"BUY", "B", "LONG"}:
        return "BUY"
    if text in {"SELL", "S", "SHORT"}:
        return "SELL"
    qty = _safe_float(leg.get("quantity"), 1.0) or 1.0
    return "SELL" if qty < 0 else "BUY"


def _leg_type(leg: dict[str, Any]) -> str:
    text = str(_first(leg.get("option_type"), leg.get("instrument_type"), leg.get("type"), default="CE")).upper()
    if "P" in text:
        return "PE"
    return "CE"


def _leg_strike(leg: dict[str, Any]) -> float | None:
    return _safe_float(_first(leg.get("strike"), leg.get("strike_price"), default=None), None)


def _leg_price(leg: dict[str, Any]) -> float | None:
    return _safe_float(_first(leg.get("entry_price"), leg.get("price"), leg.get("premium"), leg.get("ltp"), default=None), None)


def _leg_qty(leg: dict[str, Any], fallback: Any = 1) -> float:
    value = _safe_float(_first(leg.get("quantity"), leg.get("qty"), fallback, default=1), 1.0) or 1.0
    return abs(value)


def _option_payoff(option_type: str, underlying_price: float, strike: float) -> float:
    if option_type == "PE":
        return max(0.0, strike - underlying_price)
    return max(0.0, underlying_price - strike)


def _strategy_pnl(legs: list[dict[str, Any]], underlying_price: float, quantity: Any = 1) -> float:
    total = 0.0
    for leg in legs:
        strike = _leg_strike(leg)
        price = _leg_price(leg)
        if strike is None or price is None:
            raise ValueError("MISSING_LEG_DATA")
        side = _leg_side(leg)
        qty = _leg_qty(leg, quantity)
        intrinsic = _option_payoff(_leg_type(leg), underlying_price, strike)
        leg_pnl = intrinsic - price if side == "BUY" else price - intrinsic
        total += leg_pnl * qty
    return round(total, 2)


def _net_premium(legs: list[dict[str, Any]], quantity: Any = 1) -> float:
    total = 0.0
    for leg in legs:
        price = _leg_price(leg)
        if price is None:
            raise ValueError("MISSING_LEG_DATA")
        qty = _leg_qty(leg, quantity)
        total += (price if _leg_side(leg) == "BUY" else -price) * qty
    return round(total, 4)


def _validate_strategy_and_legs(strategy: str, legs: list[dict[str, Any]]) -> str:
    if strategy not in SUPPORTED_STRATEGIES:
        return "UNSUPPORTED_STRATEGY_STRUCTURE"
    min_legs = 1 if strategy in {"long_call", "long_put"} else 2
    if not legs or len(legs) < min_legs:
        return "MISSING_LEG_DATA"
    for leg in legs:
        if _leg_strike(leg) is None or _leg_price(leg) is None:
            return "MISSING_LEG_DATA"
    return ""


def _breakevens(strategy: str, legs: list[dict[str, Any]], quantity: Any = 1) -> list[float]:
    strikes = sorted([_leg_strike(l) for l in legs if _leg_strike(l) is not None])
    if not strikes:
        return []
    net_debit = _net_premium(legs, quantity) / max(_leg_qty(legs[0], quantity), 1.0)
    if strategy in {"long_call", "bull_call_spread"}:
        return [round(min(strikes) + net_debit, 2)]
    if strategy in {"long_put", "bear_put_spread"}:
        return [round(max(strikes) - net_debit, 2)]
    # credit spread approximation: net_debit is negative for credit.
    credit = abs(net_debit)
    if strategy == "bull_put_credit_spread":
        return [round(max(strikes) - credit, 2)]
    if strategy == "bear_call_credit_spread":
        return [round(min(strikes) + credit, 2)]
    return []


def build_payoff_model(strategy: str, legs: list[dict[str, Any]], *, underlying_ltp: Any = None, quantity: Any = 1) -> dict[str, Any]:
    strategy = _normalize_strategy(strategy)
    unavailable = _validate_strategy_and_legs(strategy, legs)
    if unavailable:
        return {
            "available": False,
            "unavailable_reason": unavailable,
            "max_profit": "",
            "max_loss": "",
            "breakeven_points": [],
            "payoff_points": [],
            "calculation_source": "UNAVAILABLE_NO_FAKE_PAYOFF",
        }
    strikes = [_leg_strike(l) for l in legs if _leg_strike(l) is not None]
    width = max(strikes) - min(strikes) if len(strikes) > 1 else max(50.0, (strikes[0] or 0.0) * 0.01)
    low = min(strikes) - width
    high = max(strikes) + width
    current = _safe_float(underlying_ltp, None) or sum(strikes) / len(strikes)
    grid = sorted(set([round(low + i * (high - low) / 10.0, 2) for i in range(11)] + [round(current, 2)]))
    payoff_points = [{"underlying_price": price, "estimated_pnl": _strategy_pnl(legs, price, quantity)} for price in grid]
    pnls = [float(p["estimated_pnl"]) for p in payoff_points]
    # Use grid-based bounded estimates for all structures; vertical spread edges are captured at strikes.
    return {
        "available": True,
        "unavailable_reason": "",
        "max_profit": round(max(pnls), 2) if pnls else "",
        "max_loss": round(min(pnls), 2) if pnls else "",
        "breakeven_points": _breakevens(strategy, legs, quantity),
        "payoff_points": payoff_points,
        "calculation_source": "PUBLISHED_LEG_DATA_ONLY_EXPIRY_PAYOFF",
    }


@dataclass(frozen=True)
class StrategyScenarioDataContract:
    selected_symbol: str = "ALL"
    strategy: str = ""
    trade_id: str = ""
    decision_id: str = ""
    mode: str = ""
    expiry: str = ""
    underlying_ltp: Any = ""
    legs: list[dict[str, Any]] = field(default_factory=list)
    entry_spread_value: Any = ""
    current_spread_value: Any = ""
    max_profit: Any = ""
    max_loss: Any = ""
    breakeven_points: list[Any] = field(default_factory=list)
    rr_ratio: Any = ""
    probability_of_profit: Any = ""
    expected_value: Any = ""
    payoff_points: list[dict[str, Any]] = field(default_factory=list)
    scenario_matrix: list[dict[str, Any]] = field(default_factory=list)
    greek_impact_rows: list[dict[str, Any]] = field(default_factory=list)
    iv_shift_rows: list[dict[str, Any]] = field(default_factory=list)
    theta_decay_rows: list[dict[str, Any]] = field(default_factory=list)
    data_truth_status: str = "DATA_MISSING"
    calculation_source: str = "PUBLISHED_ROWS_ONLY"
    unavailable_reason: str = "MISSING_LEG_DATA"
    summary: dict[str, Any] = field(default_factory=dict)
    empty_state: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=dict)
    last_refresh_timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StrategyScenarioBuilder:
    """Builds strategy payoff/scenario contract from published dashboard rows only."""

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        mode: str | None = None,
        position_risk: dict[str, Any] | None = None,
        option_chain_pro: dict[str, Any] | None = None,
        strategy_rows: list[dict[str, Any]] | None = None,
        scenario_payoff_rows: list[dict[str, Any]] | None = None,
        quant_scenario_rows: list[dict[str, Any]] | None = None,
        open_trades: list[dict[str, Any]] | None = None,
        closed_trades: list[dict[str, Any]] | None = None,
        greeks_rows: list[dict[str, Any]] | None = None,
        decision_rows: list[dict[str, Any]] | None = None,
    ) -> StrategyScenarioDataContract:
        symbol = str(selected_symbol or "ALL").upper()
        pr = position_risk or {}
        oc = option_chain_pro or {}
        position_rows = _for_symbol(pr.get("position_rows", []) if isinstance(pr, dict) else [], symbol)
        strategy_rows_s = _for_symbol(strategy_rows, symbol)
        open_s = _for_symbol(open_trades, symbol)
        closed_s = _for_symbol(closed_trades, symbol)
        decision_s = _for_symbol(decision_rows, symbol)
        greeks_s = _for_symbol(greeks_rows, symbol)
        source = _latest(position_rows) or _latest(strategy_rows_s) or _latest(open_s) or _latest(closed_s) or _latest(decision_s)
        if not source:
            return self._empty(symbol, mode, "MISSING_LEG_DATA", "No published strategy/position rows are available.")
        strategy = _normalize_strategy(_first(source.get("strategy"), source.get("selected_strategy"), source.get("candidate_strategy"), default=""))
        legs = _normalize_legs(source)
        if not legs and isinstance(pr, dict):
            # Position Risk publishes leg_summary rows separately; rebuild related legs by trade_id if possible.
            trade_id = str(_first(source.get("trade_id"), default=""))
            leg_rows = [r for r in pr.get("leg_summary", []) if isinstance(r, dict) and (not trade_id or str(r.get("trade_id", "")) == trade_id)]
            legs = [{k: v for k, v in row.items() if k not in {"trade_id", "leg_no"}} for row in leg_rows]
        trade_id = str(_first(source.get("trade_id"), default=""))
        decision_id = str(_first(source.get("decision_id"), default=""))
        underlying = _first(source.get("underlying_ltp"), source.get("underlying_price"), source.get("spot"), oc.get("underlying_ltp") if isinstance(oc, dict) else "", default="")
        quantity = _first(source.get("quantity"), source.get("qty"), default=1)
        payoff = build_payoff_model(strategy, legs, underlying_ltp=underlying, quantity=quantity)
        if not payoff.get("available"):
            unavailable = str(payoff.get("unavailable_reason") or "MISSING_LEG_DATA")
            return self._contract_from_source(symbol, mode, source, strategy, legs, payoff, [], [], [], unavailable, oc, greeks_s)
        base_price = _safe_float(underlying, None)
        if base_price is None:
            strikes = [_leg_strike(leg) for leg in legs if _leg_strike(leg) is not None]
            base_price = sum(strikes) / len(strikes) if strikes else 0.0
        theta = _safe_float(_first(source.get("theta"), (_latest(greeks_s).get("theta") if greeks_s else None), default=0.0), 0.0) or 0.0
        vega = _safe_float(_first(source.get("vega"), (_latest(greeks_s).get("vega") if greeks_s else None), default=0.0), 0.0) or 0.0
        scenario_matrix: list[dict[str, Any]] = []
        for pct in PRICE_MOVE_BUCKETS:
            scenario_price = round(base_price * (1.0 + pct / 100.0), 2)
            base_pnl = _strategy_pnl(legs, scenario_price, quantity)
            for iv_shift in IV_SHIFT_BUCKETS:
                for time_shift in TIME_SHIFT_BUCKETS:
                    time_factor = 0.0 if time_shift == "current" else 0.5 if time_shift == "mid_to_expiry" else 1.0
                    theta_impact = round(theta * time_factor, 2)
                    iv_impact = round(vega * iv_shift, 2)
                    scenario_matrix.append({
                        "price_move_pct": pct,
                        "underlying_price": scenario_price,
                        "iv_shift_points": iv_shift,
                        "time_shift": time_shift,
                        "estimated_pnl": round(base_pnl + theta_impact + iv_impact, 2),
                        "theta_impact": theta_impact,
                        "iv_impact": iv_impact,
                        "data_truth_status": "PUBLISHED_LEG_DATA",
                    })
        greek_rows = [{
            "source": "PUBLISHED_GREEKS_OR_STRATEGY_ROW",
            "delta": _first(source.get("delta"), _latest(greeks_s).get("delta") if greeks_s else "", default=""),
            "gamma": _first(source.get("gamma"), _latest(greeks_s).get("gamma") if greeks_s else "", default=""),
            "theta": theta,
            "vega": vega,
            "iv": _first(source.get("iv"), source.get("implied_volatility"), _latest(greeks_s).get("iv") if greeks_s else "", default=""),
        }]
        iv_rows = [{"iv_shift_points": shift, "vega": vega, "estimated_iv_impact": round(vega * shift, 2)} for shift in IV_SHIFT_BUCKETS]
        theta_rows = [{"time_shift": shift, "theta": theta, "estimated_theta_impact": round(theta * (0.0 if shift == "current" else 0.5 if shift == "mid_to_expiry" else 1.0), 2)} for shift in TIME_SHIFT_BUCKETS]
        return self._contract_from_source(symbol, mode, source, strategy, legs, payoff, scenario_matrix, greek_rows, iv_rows, "", oc, greeks_s, theta_rows)

    def _contract_from_source(
        self,
        symbol: str,
        mode: str | None,
        source: dict[str, Any],
        strategy: str,
        legs: list[dict[str, Any]],
        payoff: dict[str, Any],
        scenario_matrix: list[dict[str, Any]],
        greek_rows: list[dict[str, Any]],
        iv_rows: list[dict[str, Any]],
        unavailable: str,
        option_chain_pro: dict[str, Any] | None,
        greeks_rows: list[dict[str, Any]],
        theta_rows: list[dict[str, Any]] | None = None,
    ) -> StrategyScenarioDataContract:
        available = not unavailable and bool(payoff.get("available"))
        summary = {
            "available": available,
            "scenario_rows": len(scenario_matrix),
            "payoff_points": len(payoff.get("payoff_points", [])),
            "leg_count": len(legs),
            "unavailable_reason": unavailable,
        }
        empty_state = {
            "is_empty": not available,
            "safe_state": "SCENARIO_UNAVAILABLE" if not available else "SCENARIO_AVAILABLE",
            "message": "Strategy scenario is unavailable because exact published leg data or supported strategy structure is missing." if not available else "Published strategy scenario rows are available.",
            "fake_rows": False,
            "missing_data_policy": "No fake legs, no fake payoff rows and no fake scenario matrix are generated.",
        }
        return StrategyScenarioDataContract(
            selected_symbol=symbol,
            strategy=strategy,
            trade_id=str(_first(source.get("trade_id"), default="")),
            decision_id=str(_first(source.get("decision_id"), default="")),
            mode=str(_first(source.get("mode"), source.get("execution_mode"), default=mode or "")),
            expiry=str(_first(source.get("expiry"), source.get("selected_expiry"), option_chain_pro.get("selected_expiry") if isinstance(option_chain_pro, dict) else "", default="")),
            underlying_ltp=_first(source.get("underlying_ltp"), source.get("underlying_price"), source.get("spot"), option_chain_pro.get("underlying_ltp") if isinstance(option_chain_pro, dict) else "", default=""),
            legs=legs,
            entry_spread_value=_first(source.get("entry_spread_value"), source.get("entry_spread"), default=""),
            current_spread_value=_first(source.get("current_spread_value"), source.get("current_spread"), default=""),
            max_profit=_first(source.get("max_profit"), payoff.get("max_profit"), default=""),
            max_loss=_first(source.get("max_loss"), payoff.get("max_loss"), default=""),
            breakeven_points=list(_first(source.get("breakeven_points"), payoff.get("breakeven_points"), default=[])),
            rr_ratio=_first(source.get("rr_ratio"), source.get("risk_reward"), default=""),
            probability_of_profit=_first(source.get("probability_of_profit"), source.get("pop"), default=""),
            expected_value=_first(source.get("expected_value"), source.get("ev"), default=""),
            payoff_points=list(payoff.get("payoff_points", [])),
            scenario_matrix=scenario_matrix,
            greek_impact_rows=greek_rows or [{"message": "No published Greeks rows found."}],
            iv_shift_rows=iv_rows,
            theta_decay_rows=theta_rows or [],
            data_truth_status="PUBLISHED_LEG_DATA" if available else "DATA_MISSING",
            calculation_source=str(payoff.get("calculation_source", "PUBLISHED_ROWS_ONLY")),
            unavailable_reason=unavailable,
            summary=summary,
            empty_state=empty_state,
            drilldown_links=[
                {"title": "Position Risk Monitor", "page_id": "positionrisk", "description": "Open position risk and payoff profile."},
                {"title": "Option Chain Pro", "page_id": "optionchainpro", "description": "Inspect strike/Greeks/OI truth."},
                {"title": "Unified Daily Trading Cockpit", "page_id": "commandcockpit", "description": "Return to action-first daily view."},
                {"title": "Backtest Replay Trust", "page_id": "backtestreplaytrust", "description": "Verify replay truth mode, option premium coverage and proxy warnings."},
            ],
            safety_contract={
                "read_published_rows_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
                "scenario_uses_published_leg_data_only": True,
            },
            last_refresh_timestamp=_now_iso(),
        )

    def _empty(self, symbol: str, mode: str | None, unavailable: str, message: str) -> StrategyScenarioDataContract:
        return StrategyScenarioDataContract(
            selected_symbol=symbol,
            mode=mode or "",
            data_truth_status="DATA_MISSING",
            unavailable_reason=unavailable,
            calculation_source="UNAVAILABLE_NO_FAKE_SCENARIO",
            summary={"available": False, "scenario_rows": 0, "payoff_points": 0, "leg_count": 0, "unavailable_reason": unavailable},
            empty_state={"is_empty": True, "safe_state": "SCENARIO_UNAVAILABLE", "message": message, "fake_rows": False, "missing_data_policy": "No fake legs/payoff/scenario rows are generated."},
            drilldown_links=[
                {"title": "Position Risk Monitor", "page_id": "positionrisk", "description": "Check whether exact leg rows exist."},
                {"title": "Option Chain Pro", "page_id": "optionchainpro", "description": "Check option-chain truth."},
                {"title": "Backtest Replay Trust", "page_id": "backtestreplaytrust", "description": "Check replay/option premium availability."},
            ],
            safety_contract={
                "read_published_rows_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
            },
            last_refresh_timestamp=_now_iso(),
        )


def build_strategy_scenario(**kwargs: Any) -> StrategyScenarioDataContract:
    return StrategyScenarioBuilder().build(**kwargs)
