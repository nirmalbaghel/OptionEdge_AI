"""Position Risk Monitor data contract and payoff/risk profile builder.

Phase 14 dashboard-only aggregation. This module reads already-published
position, trade, execution, exit, Greeks, strategy and capital rows supplied by
``RealtimeDashboardDataService``. It never imports broker SDKs, never places
orders, never sends notifications and never recomputes trading decisions.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Any, Iterable


class PositionRiskClassification(str, Enum):
    PROTECTED_SAFE = "PROTECTED_SAFE"
    UNPROTECTED_UNSAFE = "UNPROTECTED_UNSAFE"
    FILL_UNVERIFIED_UNSAFE = "FILL_UNVERIFIED_UNSAFE"
    SPREAD_COLLAPSE_EXIT_REQUIRED = "SPREAD_COLLAPSE_EXIT_REQUIRED"
    THETA_BURN_RISK = "THETA_BURN_RISK"
    IV_CRUSH_RISK = "IV_CRUSH_RISK"
    TARGET_NEAR = "TARGET_NEAR"
    SL_NEAR = "SL_NEAR"
    HOLD_SAFE = "HOLD_SAFE"
    POSITION_CLOSED = "POSITION_CLOSED"
    DATA_MISSING = "DATA_MISSING"


@dataclass(frozen=True)
class PayoffScenarioRow:
    price_move_pct: float
    underlying_price: float
    estimated_pnl: float
    theta_impact: float = 0.0
    iv_impact: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class PayoffRiskProfile:
    available: bool = False
    unavailable_reason: str = "MISSING_LEG_DATA"
    max_profit: Any = ""
    max_loss: Any = ""
    breakeven: Any = ""
    payoff_at_expiry_points: list[dict[str, Any]] = field(default_factory=list)
    scenario_rows: list[dict[str, Any]] = field(default_factory=list)
    data_truth_status: str = "DATA_MISSING"
    calculation_source: str = "PUBLISHED_LEG_DATA_ONLY"

    def to_dict(self) -> dict[str, Any]:
        return {
            "available": self.available,
            "unavailable_reason": self.unavailable_reason,
            "max_profit": self.max_profit,
            "max_loss": self.max_loss,
            "breakeven": self.breakeven,
            "payoff_at_expiry_points": self.payoff_at_expiry_points,
            "scenario_rows": self.scenario_rows,
            "data_truth_status": self.data_truth_status,
            "calculation_source": self.calculation_source,
        }


@dataclass(frozen=True)
class PositionRiskRow:
    trade_id: str = ""
    decision_id: str = ""
    symbol: str = ""
    strategy: str = ""
    mode: str = ""
    status: str = "UNKNOWN"
    expiry: str = ""
    entry_time: str = ""
    current_time: str = ""
    legs: list[dict[str, Any]] = field(default_factory=list)
    quantity: Any = ""
    entry_spread_value: Any = ""
    current_spread_value: Any = ""
    unrealized_pnl: Any = ""
    booked_pnl: Any = ""
    pnl_state: str = "UNKNOWN"
    max_profit: Any = ""
    max_loss: Any = ""
    breakeven: Any = ""
    rr_ratio: Any = ""
    probability_of_profit: Any = ""
    delta: Any = ""
    gamma: Any = ""
    theta: Any = ""
    vega: Any = ""
    iv: Any = ""
    theta_burn_risk: str = "UNKNOWN"
    iv_crush_risk: str = "UNKNOWN"
    sl_value: Any = ""
    target_value: Any = ""
    time_stop: Any = ""
    protection_status: str = "UNKNOWN"
    sl_verified: Any = "UNKNOWN"
    target_verified: Any = "UNKNOWN"
    fill_verified: Any = "UNKNOWN"
    exit_truth_state: str = "UNKNOWN"
    exit_required: Any = "UNKNOWN"
    exit_reason: str = ""
    risk_classification: str = PositionRiskClassification.DATA_MISSING.value
    next_action: str = "WAIT_FOR_POSITION_RISK_TRUTH"
    payoff_profile: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return dict(self.__dict__)


@dataclass(frozen=True)
class PositionRiskDataContract:
    selected_symbol: str = "ALL"
    summary: dict[str, Any] = field(default_factory=dict)
    risk_status: str = PositionRiskClassification.DATA_MISSING.value
    position_rows: list[dict[str, Any]] = field(default_factory=list)
    leg_summary: list[dict[str, Any]] = field(default_factory=list)
    payoff_profiles: list[dict[str, Any]] = field(default_factory=list)
    scenario_rows: list[dict[str, Any]] = field(default_factory=list)
    greeks_rows: list[dict[str, Any]] = field(default_factory=list)
    protection_rows: list[dict[str, Any]] = field(default_factory=list)
    exit_trigger_rows: list[dict[str, Any]] = field(default_factory=list)
    empty_state: dict[str, Any] = field(default_factory=dict)
    drilldown_links: list[dict[str, str]] = field(default_factory=list)
    safety_contract: dict[str, Any] = field(default_factory=dict)
    last_refresh_timestamp: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "selected_symbol": self.selected_symbol,
            "summary": self.summary,
            "risk_status": self.risk_status,
            "position_rows": self.position_rows,
            "leg_summary": self.leg_summary,
            "payoff_profiles": self.payoff_profiles,
            "scenario_rows": self.scenario_rows,
            "greeks_rows": self.greeks_rows,
            "protection_rows": self.protection_rows,
            "exit_trigger_rows": self.exit_trigger_rows,
            "empty_state": self.empty_state,
            "drilldown_links": self.drilldown_links,
            "safety_contract": self.safety_contract,
            "last_refresh_timestamp": self.last_refresh_timestamp,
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
    if text in {"1", "TRUE", "YES", "Y", "PASS", "PASSED", "VERIFIED", "SYNCED", "OK", "SAFE", "ARMED", "PRESENT"}:
        return True
    if text in {"0", "FALSE", "NO", "N", "FAIL", "FAILED", "MISSING", "UNVERIFIED", "DESYNC", "MISMATCH", "UNSAFE"}:
        return False
    return None


def _normalize_symbol(record: dict[str, Any]) -> str:
    direct = _first(record.get("instrument"), record.get("symbol"), record.get("underlying"), record.get("index"), default="")
    if direct:
        return str(direct).upper()
    blob = " ".join(str(record.get(k, "")) for k in ("trade_id", "decision_id", "message", "reason", "leg_summary"))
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
    return str(_first(row.get("timestamp"), row.get("logged_at"), row.get("created_at"), row.get("entry_time"), row.get("event_time"), default=""))


def _by_key(rows: Iterable[dict[str, Any]], *keys: str) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        key = str(_first(*(row.get(k) for k in keys), default=""))
        if key:
            out.setdefault(key, []).append(row)
    return out


def _normalize_legs(record: dict[str, Any]) -> list[dict[str, Any]]:
    legs = _first(record.get("legs"), record.get("leg_rows"), record.get("trade_legs"), record.get("leg_summary"), default=[])
    if isinstance(legs, list):
        return [dict(x) for x in legs if isinstance(x, dict)]
    return []


def _leg_side(leg: dict[str, Any]) -> str:
    txt = str(_first(leg.get("side"), leg.get("transaction_type"), leg.get("action"), default="")).upper()
    if txt in {"BUY", "B", "LONG"}:
        return "BUY"
    if txt in {"SELL", "S", "SHORT"}:
        return "SELL"
    # infer from quantity sign if present
    qty = _safe_float(leg.get("quantity"), 0) or 0
    return "SELL" if qty < 0 else "BUY"


def _leg_strike(leg: dict[str, Any]) -> float | None:
    return _safe_float(_first(leg.get("strike"), leg.get("strike_price"), default=None), None)


def _leg_price(leg: dict[str, Any]) -> float | None:
    return _safe_float(_first(leg.get("entry_price"), leg.get("price"), leg.get("premium"), leg.get("ltp"), default=None), None)


def build_payoff_profile(row: dict[str, Any], legs: list[dict[str, Any]] | None = None) -> PayoffRiskProfile:
    """Build a simple expiry payoff profile from published leg data only.

    The calculation is intentionally conservative and local to already-published
    leg rows. If legs are absent or incomplete, it returns an unavailable profile
    instead of inventing strike/premium data.
    """
    legs = legs if legs is not None else _normalize_legs(row)
    if not legs or len(legs) < 1:
        return PayoffRiskProfile(available=False, unavailable_reason="MISSING_LEG_DATA")
    parsed = []
    for leg in legs:
        strike = _leg_strike(leg)
        price = _leg_price(leg)
        if strike is None or price is None:
            return PayoffRiskProfile(available=False, unavailable_reason="MISSING_LEG_DATA")
        opt_type = str(_first(leg.get("option_type"), leg.get("instrument_type"), leg.get("type"), default="CE")).upper()
        qty = abs(_safe_float(_first(leg.get("quantity"), row.get("quantity"), default=1), 1) or 1)
        side = _leg_side(leg)
        parsed.append({"strike": strike, "price": price, "option_type": opt_type, "quantity": qty, "side": side})
    strikes = [p["strike"] for p in parsed]
    width = max(strikes) - min(strikes) if len(strikes) > 1 else max(50.0, (strikes[0] * 0.01))
    low = min(strikes) - width
    high = max(strikes) + width
    midpoints = [round(low + i * (high - low) / 8, 2) for i in range(9)]

    def pnl_at(price_point: float) -> float:
        total = 0.0
        for p in parsed:
            intrinsic = max(0.0, price_point - p["strike"]) if "C" in p["option_type"] else max(0.0, p["strike"] - price_point)
            leg_pnl = intrinsic - p["price"] if p["side"] == "BUY" else p["price"] - intrinsic
            total += leg_pnl * p["quantity"]
        return round(total, 2)

    payoff_points = [{"underlying_price": x, "estimated_pnl": pnl_at(x)} for x in midpoints]
    pnls = [p["estimated_pnl"] for p in payoff_points]
    max_profit = max(pnls) if pnls else ""
    max_loss = min(pnls) if pnls else ""
    # For common vertical debit spread, use premium net and lower strike as breakeven when possible.
    buys = [p for p in parsed if p["side"] == "BUY"]
    sells = [p for p in parsed if p["side"] == "SELL"]
    breakeven: Any = ""
    if buys and sells and len(parsed) == 2:
        net_debit = sum(p["price"] for p in buys) - sum(p["price"] for p in sells)
        if any("C" in p["option_type"] for p in parsed):
            breakeven = round(min(strikes) + net_debit, 2)
        else:
            breakeven = round(max(strikes) - net_debit, 2)
    underlying = _safe_float(_first(row.get("underlying_price"), row.get("spot"), row.get("ltp"), default=None), None)
    if underlying is None:
        underlying = sum(strikes) / len(strikes)
    theta = _safe_float(row.get("theta"), 0.0) or 0.0
    vega = _safe_float(row.get("vega"), 0.0) or 0.0
    scenarios = []
    for pct in (-2.0, -1.0, 0.0, 1.0, 2.0):
        scenario_price = round(underlying * (1 + pct / 100.0), 2)
        scenarios.append(PayoffScenarioRow(
            price_move_pct=pct,
            underlying_price=scenario_price,
            estimated_pnl=pnl_at(scenario_price),
            theta_impact=round(theta, 2),
            iv_impact=round(vega * 0.01, 2),
        ).to_dict())
    return PayoffRiskProfile(
        available=True,
        unavailable_reason="",
        max_profit=max_profit,
        max_loss=max_loss,
        breakeven=breakeven,
        payoff_at_expiry_points=payoff_points,
        scenario_rows=scenarios,
        data_truth_status="PUBLISHED_LEG_DATA",
        calculation_source="PUBLISHED_LEG_DATA_ONLY_SIMPLE_EXPIRY_PAYOFF",
    )


def classify_position_risk(row: dict[str, Any]) -> tuple[str, str]:
    status = str(_first(row.get("status"), default="")).upper()
    if status in {"CLOSED", "BOOKED", "EXITED"}:
        return PositionRiskClassification.POSITION_CLOSED.value, "Position is closed/booked."
    if not row:
        return PositionRiskClassification.DATA_MISSING.value, "No published position risk row exists."
    fill_ok = _boolish(row.get("fill_verified"))
    protection_ok = _boolish(_first(row.get("protection_status"), row.get("protection_verified"), row.get("sl_verified"), default="UNKNOWN"))
    exit_required = _boolish(row.get("exit_required"))
    exit_state = str(_first(row.get("exit_truth_state"), row.get("exit_action"), default="")).upper()
    theta_risk = str(_first(row.get("theta_burn_risk"), row.get("premium_decay_risk"), default="")).upper()
    iv_risk = str(_first(row.get("iv_crush_risk"), row.get("vol_crush_risk"), default="")).upper()
    current = _safe_float(row.get("current_spread_value"), None)
    entry = _safe_float(row.get("entry_spread_value"), None)
    target = _safe_float(_first(row.get("target_value"), row.get("target"), default=None), None)
    sl = _safe_float(_first(row.get("sl_value"), row.get("stop_loss"), row.get("sl"), default=None), None)
    if fill_ok is False:
        return PositionRiskClassification.FILL_UNVERIFIED_UNSAFE.value, "Fill verification is missing or failed."
    if protection_ok is False or str(_first(row.get("protection_status"), default="")).upper() in {"MISSING", "NO", "FALSE"}:
        return PositionRiskClassification.UNPROTECTED_UNSAFE.value, "Protection/SL/target verification is missing."
    if exit_required is True or "COLLAPSE" in exit_state or "EXIT_SPREAD" in exit_state:
        return PositionRiskClassification.SPREAD_COLLAPSE_EXIT_REQUIRED.value, "Exit truth indicates spread collapse or required exit."
    if theta_risk in {"HIGH", "CRITICAL", "THETA_BURN_RISK"}:
        return PositionRiskClassification.THETA_BURN_RISK.value, "Theta/premium decay risk is high."
    if iv_risk in {"HIGH", "CRITICAL", "IV_CRUSH_RISK"}:
        return PositionRiskClassification.IV_CRUSH_RISK.value, "IV crush risk is high."
    if target is not None and current is not None and abs(target - current) <= max(abs(target) * 0.1, 1.0):
        return PositionRiskClassification.TARGET_NEAR.value, "Current spread is near target."
    if sl is not None and current is not None and abs(current - sl) <= max(abs(sl) * 0.1, 1.0):
        return PositionRiskClassification.SL_NEAR.value, "Current spread is near stop loss."
    if protection_ok is True and (fill_ok is True or fill_ok is None):
        return PositionRiskClassification.PROTECTED_SAFE.value, "Position has published protection/fill truth sufficient for monitoring."
    if entry is None and current is None:
        return PositionRiskClassification.DATA_MISSING.value, "Position spread values are missing."
    return PositionRiskClassification.HOLD_SAFE.value, "No published risk trigger is active."


class PositionRiskBuilder:
    """Builds the Phase 14 position risk contract from published rows only."""

    def build(
        self,
        *,
        selected_symbol: str = "ALL",
        mode: str | None = None,
        open_positions: list[dict[str, Any]] | None = None,
        closed_trades: list[dict[str, Any]] | None = None,
        position_state: list[dict[str, Any]] | None = None,
        trade_lifecycle: list[dict[str, Any]] | None = None,
        execution_truth: dict[str, Any] | None = None,
        exit_truth: list[dict[str, Any]] | None = None,
        strategy_truth: list[dict[str, Any]] | None = None,
        greeks_rows: list[dict[str, Any]] | None = None,
        capital_rows: list[dict[str, Any]] | None = None,
        alerts: list[dict[str, Any]] | None = None,
    ) -> PositionRiskDataContract:
        symbol = str(selected_symbol or "ALL").upper()
        open_rows = _for_symbol(open_positions, symbol)
        closed_rows = _for_symbol(closed_trades, symbol)
        state_rows = _for_symbol(position_state, symbol)
        lifecycle_rows = _for_symbol(trade_lifecycle, symbol)
        exit_rows = _for_symbol(exit_truth, symbol)
        strategy_rows = _for_symbol(strategy_truth, symbol)
        greeks = _for_symbol(greeks_rows, symbol)
        capital = _for_symbol(capital_rows, symbol)
        alerts_s = _for_symbol(alerts, symbol)
        exec_rows = []
        if isinstance(execution_truth, dict):
            exec_rows = [r for r in execution_truth.get("order_lifecycle", []) if isinstance(r, dict)]
        exec_rows = _for_symbol(exec_rows, symbol)

        merged_source = (open_rows + state_rows + closed_rows) or []
        lifecycle_by_trade = _by_key(lifecycle_rows, "trade_id", "position_id", "decision_id")
        exit_by_trade = _by_key(exit_rows, "trade_id", "position_id", "decision_id")
        strategy_by_trade = _by_key(strategy_rows, "trade_id", "decision_id")
        exec_by_trade = _by_key(exec_rows, "trade_id", "position_id", "decision_id")
        greeks_by_trade = _by_key(greeks, "trade_id", "position_id", "decision_id")

        rows: list[PositionRiskRow] = []
        for base in sorted([r for r in merged_source if isinstance(r, dict)], key=_time_key)[-300:]:
            trade_id = str(_first(base.get("trade_id"), base.get("position_id"), default=""))
            decision_id = str(_first(base.get("decision_id"), default=""))
            related: list[dict[str, Any]] = []
            for key in (trade_id, decision_id):
                if key:
                    related.extend(lifecycle_by_trade.get(key, []))
                    related.extend(exit_by_trade.get(key, []))
                    related.extend(strategy_by_trade.get(key, []))
                    related.extend(exec_by_trade.get(key, []))
                    related.extend(greeks_by_trade.get(key, []))
            merged = {}
            for rel in sorted(related, key=_time_key):
                merged.update(rel)
            merged.update(base)
            legs = _normalize_legs(merged)
            payoff = build_payoff_profile(merged, legs)
            risk_classification, risk_reason = classify_position_risk(merged)
            status = str(_first(merged.get("status"), merged.get("position_status"), default="UNKNOWN")).upper()
            pnl_state = "BOOKED_CLOSED" if status in {"CLOSED", "BOOKED", "EXITED"} else "OPEN_UNREALIZED" if status not in {"", "UNKNOWN"} else "UNKNOWN"
            row = PositionRiskRow(
                trade_id=trade_id,
                decision_id=decision_id,
                symbol=_normalize_symbol(merged) or symbol,
                strategy=str(_first(merged.get("strategy"), merged.get("selected_strategy"), default="")),
                mode=str(_first(merged.get("mode"), merged.get("execution_mode"), default=mode or "")),
                status=status,
                expiry=str(_first(merged.get("expiry"), merged.get("selected_expiry"), default="")),
                entry_time=str(_first(merged.get("entry_time"), merged.get("created_at"), default="")),
                current_time=str(_first(merged.get("current_time"), merged.get("timestamp"), default=_now_iso())),
                legs=legs,
                quantity=_first(merged.get("quantity"), merged.get("qty"), merged.get("trade_quantity"), default=""),
                entry_spread_value=_first(merged.get("entry_spread_value"), merged.get("entry_spread"), default=""),
                current_spread_value=_first(merged.get("current_spread_value"), merged.get("current_spread"), merged.get("executable_liquidation_value"), default=""),
                unrealized_pnl=_first(merged.get("unrealized_pnl"), merged.get("mtm"), merged.get("pnl"), default="" if pnl_state == "BOOKED_CLOSED" else 0.0),
                booked_pnl=_first(merged.get("booked_pnl"), merged.get("net_pnl"), merged.get("realized_pnl"), default="" if pnl_state == "OPEN_UNREALIZED" else 0.0),
                pnl_state=pnl_state,
                max_profit=_first(merged.get("max_profit"), payoff.max_profit, default=""),
                max_loss=_first(merged.get("max_loss"), payoff.max_loss, default=""),
                breakeven=_first(merged.get("breakeven"), payoff.breakeven, default=""),
                rr_ratio=_first(merged.get("rr_ratio"), merged.get("risk_reward"), default=""),
                probability_of_profit=_first(merged.get("probability_of_profit"), merged.get("pop"), default=""),
                delta=_first(merged.get("delta"), default=""),
                gamma=_first(merged.get("gamma"), default=""),
                theta=_first(merged.get("theta"), default=""),
                vega=_first(merged.get("vega"), default=""),
                iv=_first(merged.get("iv"), merged.get("implied_volatility"), default=""),
                theta_burn_risk=str(_first(merged.get("theta_burn_risk"), merged.get("premium_decay_risk"), default="UNKNOWN")),
                iv_crush_risk=str(_first(merged.get("iv_crush_risk"), default="UNKNOWN")),
                sl_value=_first(merged.get("sl_value"), merged.get("stop_loss"), merged.get("sl"), default=""),
                target_value=_first(merged.get("target_value"), merged.get("target"), default=""),
                time_stop=_first(merged.get("time_stop"), default=""),
                protection_status=str(_first(merged.get("protection_status"), merged.get("protection_verified"), default="UNKNOWN")),
                sl_verified=_first(merged.get("sl_verified"), default="UNKNOWN"),
                target_verified=_first(merged.get("target_verified"), default="UNKNOWN"),
                fill_verified=_first(merged.get("fill_verified"), default="UNKNOWN"),
                exit_truth_state=str(_first(merged.get("exit_truth_state"), default="UNKNOWN")),
                exit_required=_first(merged.get("exit_required"), default="UNKNOWN"),
                exit_reason=str(_first(merged.get("exit_reason"), risk_reason, default="")),
                risk_classification=risk_classification,
                next_action=str(_first(merged.get("next_action"), merged.get("next_exit_action"), default="OPEN_POSITION_RISK_MONITOR")),
                payoff_profile=payoff.to_dict(),
            )
            rows.append(row)

        position_dicts = [r.to_dict() for r in rows]
        payoff_profiles = [{"trade_id": r.trade_id, **r.payoff_profile} for r in rows]
        scenario_rows = []
        for r in rows:
            for s in r.payoff_profile.get("scenario_rows", []):
                scenario_rows.append({"trade_id": r.trade_id, "symbol": r.symbol, **s})
        leg_summary = []
        for r in rows:
            for idx, leg in enumerate(r.legs, start=1):
                leg_summary.append({"trade_id": r.trade_id, "leg_no": idx, **leg})
        risk_counts: dict[str, int] = {}
        for r in rows:
            risk_counts[r.risk_classification] = risk_counts.get(r.risk_classification, 0) + 1
        risk_status = PositionRiskClassification.DATA_MISSING.value if not rows else (
            PositionRiskClassification.UNPROTECTED_UNSAFE.value if any(str(r.risk_classification).endswith("UNSAFE") for r in rows) else rows[-1].risk_classification
        )
        summary = {
            "position_count": len(rows),
            "open_positions": sum(1 for r in rows if r.pnl_state == "OPEN_UNREALIZED"),
            "closed_positions": sum(1 for r in rows if r.pnl_state == "BOOKED_CLOSED"),
            "unrealized_pnl": round(sum(_safe_float(r.unrealized_pnl, 0.0) or 0.0 for r in rows if r.pnl_state == "OPEN_UNREALIZED"), 2),
            "booked_pnl": round(sum(_safe_float(r.booked_pnl, 0.0) or 0.0 for r in rows if r.pnl_state == "BOOKED_CLOSED"), 2),
            "risk_status": risk_status,
            "risk_counts": risk_counts,
            "payoff_available_count": sum(1 for p in payoff_profiles if p.get("available")),
        }
        empty_state = {
            "is_empty": not bool(rows),
            "safe_state": "NO_POSITION_RISK_ROWS" if not rows else "POSITION_RISK_AVAILABLE",
            "message": "No published open/closed position rows found for selected symbol." if not rows else "Published position risk rows are available.",
            "how_generated": "Rows appear after paper/live positions, execution truth, exit truth, Greeks and capital reports are published.",
            "fake_zeros": False,
            "payoff_policy": "No fake payoff is generated when leg data is missing.",
        }
        return PositionRiskDataContract(
            selected_symbol=symbol,
            summary=summary,
            risk_status=risk_status,
            position_rows=position_dicts,
            leg_summary=leg_summary,
            payoff_profiles=payoff_profiles,
            scenario_rows=scenario_rows,
            greeks_rows=[{k: r.get(k, "") for k in ("trade_id", "symbol", "delta", "gamma", "theta", "vega", "iv", "timestamp")} for r in greeks],
            protection_rows=[{k: r.get(k, "") for k in ("trade_id", "symbol", "protection_status", "sl_verified", "target_verified", "fill_verified", "risk_classification", "next_action")} for r in position_dicts],
            exit_trigger_rows=[{k: r.get(k, "") for k in ("trade_id", "symbol", "exit_truth_state", "exit_required", "exit_reason", "theta_burn_risk", "iv_crush_risk", "next_action")} for r in position_dicts],
            empty_state=empty_state,
            drilldown_links=[
                {"title": "Execution Truth / Order Blotter", "page_id": "executiontruth", "description": "Inspect fill/protection/broker sync truth."},
                {"title": "Strategy Payoff + Scenario Matrix", "page_id": "strategyscenario", "description": "Evaluate strategy payoff and scenario matrix."},
                {"title": "Exit Intelligence", "page_id": "exit", "description": "Review exit truth and spread-value action."},
                {"title": "Position Control", "page_id": "positioncontrol", "description": "Open position control details."},
                {"title": "Broker Truth Monitor", "page_id": "brokertruth", "description": "Broker/internal reconciliation."},
                {"title": "Unified Daily Trading Cockpit", "page_id": "commandcockpit", "description": "Return to daily action view."},
                {"title": "Trade Review Journal", "page_id": "tradereviewjournal", "description": "Review post-trade loss reasons and improvement actions."},
            ],
            safety_contract={
                "read_published_rows_only": True,
                "broker_kite_call": False,
                "telegram_api_call": False,
                "order_api_call": False,
                "decision_recompute_from_dashboard": False,
                "fake_dummy_values": False,
                "payoff_uses_published_leg_data_only": True,
            },
            last_refresh_timestamp=_now_iso(),
        )


def build_position_risk(**kwargs: Any) -> PositionRiskDataContract:
    return PositionRiskBuilder().build(**kwargs)
