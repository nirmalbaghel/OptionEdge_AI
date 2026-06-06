from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Tuple

from optionedge_ai.contracts.models import OptionLeg
from .models import PortfolioExposureRow, PortfolioScenarioRow, PortfolioRiskDecision, now_iso


def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


def _s(v: Any, default: str = "") -> str:
    return str(v if v not in (None, "") else default)


class PortfolioGreeksCommandCenter:
    """Desk-grade portfolio risk command center used by PAPER and LIVE.

    The engine does not guess market data. It uses the proposed trade legs,
    broker/account state when available, and configuration limits. When broker
    truth is required and unreadable, it fails closed in LIVE/RESTRICTED mode.
    """

    def __init__(self, settings: Any | None = None, broker: Any | None = None) -> None:
        self.settings = settings
        self.broker = broker

    def _get(self, path: str, default: Any = None) -> Any:
        try:
            return self.settings.get(path, default) if self.settings is not None else default
        except Exception:
            return default

    def _bool(self, path: str, default: bool = False) -> bool:
        return bool(self._get(path, default))

    def _float(self, path: str, default: float = 0.0) -> float:
        return _f(self._get(path, default), default)

    def evaluate(self, proposed_legs: List[OptionLeg], instrument: str = "", strategy: str = "", mode: str = "PAPER") -> PortfolioRiskDecision:
        enabled = self._bool("portfolio_risk.enabled", True)
        mode = str(mode or self._get("app.mode", "PAPER")).upper()
        if not enabled:
            return PortfolioRiskDecision(now_iso(), instrument, strategy, True, "DISABLED", "ALLOW", reasons=["Portfolio Risk Command Center disabled by config."])

        capital_available, capital_used, daily_pnl, open_positions, broker_ok, broker_reason, broker_positions = self._read_broker_truth(mode)
        if capital_available <= 0:
            simulated = self._float("risk.simulated_capital", 200000.0)
            capital_available = max(1.0, simulated - capital_used)

        planned_rows = self._leg_rows(proposed_legs, instrument, strategy)
        broker_rows = self._broker_position_rows(broker_positions)
        all_rows = planned_rows + broker_rows
        totals = self._aggregate_totals(all_rows)
        exposure_rows = self._exposure_rows(all_rows, capital_available)
        scenario_rows = self._scenario_rows(totals, capital_available)

        max_loss = self._estimate_max_loss(proposed_legs)
        capital_at_risk = max(max_loss, totals["capital_at_risk"])
        heat = 100.0 * capital_at_risk / max(capital_available, 1.0)
        same_exp_conc = self._max_concentration(exposure_rows, "expiry")
        corr_pct = self._correlated_exposure_pct(exposure_rows, capital_available)
        gap_1 = abs(totals["net_delta"] * 0.01) + abs(totals["net_gamma"] * (0.01 ** 2) * 0.5)
        gap_2 = abs(totals["net_delta"] * 0.02) + abs(totals["net_gamma"] * (0.02 ** 2) * 0.5)
        vol_up = abs(totals["net_vega"] * 0.10)
        vol_down = abs(totals["net_vega"] * -0.10)

        reasons: List[str] = ["Portfolio risk checked at proposed-trade level before execution."]
        warnings: List[str] = []
        blocks: List[str] = []
        if not broker_ok:
            msg = broker_reason or "Broker portfolio state unavailable."
            if mode in {"LIVE", "RESTRICTED"} or self._bool("portfolio_risk.block_on_broker_unreadable", True):
                blocks.append("BROKER_PORTFOLIO_TRUTH_UNREADABLE: " + msg)
            else:
                warnings.append("Broker state unavailable; PAPER uses simulated capital. " + msg)

        limits = self._limits()
        if heat > limits["max_portfolio_heat_pct"]:
            blocks.append(f"Portfolio heat too high: {heat:.2f}% > {limits['max_portfolio_heat_pct']:.2f}%")
        if same_exp_conc > limits["max_same_expiry_concentration_pct"]:
            blocks.append(f"Same-expiry concentration too high: {same_exp_conc:.2f}% > {limits['max_same_expiry_concentration_pct']:.2f}%")
        if totals["net_theta"] < -abs(limits["max_negative_theta"]):
            blocks.append(f"Negative theta exposure too high: {totals['net_theta']:.2f} < -{limits['max_negative_theta']:.2f}")
        if abs(totals["net_gamma"]) > limits["max_abs_gamma"]:
            blocks.append(f"Gamma exposure too high: {totals['net_gamma']:.6f} > {limits['max_abs_gamma']:.6f}")
        if abs(totals["net_vega"]) > limits["max_abs_vega"]:
            blocks.append(f"Vega exposure too high: {totals['net_vega']:.2f} > {limits['max_abs_vega']:.2f}")
        if corr_pct > limits["max_correlated_exposure_pct"]:
            blocks.append(f"Correlated exposure too high: {corr_pct:.2f}% > {limits['max_correlated_exposure_pct']:.2f}%")
        if 100.0 * max(abs(daily_pnl), 0.0) / max(capital_available, 1.0) > limits["max_daily_risk_pct"] and daily_pnl < 0:
            blocks.append(f"Daily loss risk exceeded: {daily_pnl:.2f}")
        if gap_2 > capital_available * limits["max_gap_risk_pct"] / 100.0:
            blocks.append(f"2% gap risk too high: {gap_2:.2f}")

        approved = not blocks
        status = "APPROVED" if approved else "BLOCKED"
        risk_mode = "DEFENSIVE" if warnings and approved else ("BLOCKED" if not approved else "NORMAL")
        next_action = "Allow the trade only if execution, capital, broker truth and data truth also approve." if approved else "Do not execute. Reduce size, choose lower concentration, or wait for better risk balance."
        decision = PortfolioRiskDecision(
            timestamp=now_iso(), instrument=instrument, strategy=strategy, approved=approved, status=status,
            action="ALLOW" if approved else "BLOCK_TRADE", risk_mode=risk_mode,
            portfolio_heat=round(heat, 4), max_portfolio_heat=limits["max_portfolio_heat_pct"],
            capital_at_risk=round(capital_at_risk, 2), capital_available=round(capital_available, 2), capital_used=round(capital_used, 2),
            net_delta=round(totals["net_delta"], 6), net_gamma=round(totals["net_gamma"], 8),
            net_theta=round(totals["net_theta"], 6), net_vega=round(totals["net_vega"], 6),
            max_loss_estimate=round(max_loss, 2), gap_risk_1pct=round(gap_1, 2), gap_risk_2pct=round(gap_2, 2),
            vol_up_10pct_risk=round(vol_up, 2), vol_down_10pct_risk=round(vol_down, 2),
            same_expiry_concentration_pct=round(same_exp_conc, 2), correlated_exposure_pct=round(corr_pct, 2),
            max_daily_risk_pct=limits["max_daily_risk_pct"], open_positions=open_positions, daily_pnl=round(daily_pnl, 2),
            reasons=reasons + blocks, warnings=warnings, exposure_rows=exposure_rows, scenario_rows=scenario_rows,
            allocation={"capital_available": round(capital_available, 2), "max_new_trade_risk": round(capital_available * limits["max_new_trade_risk_pct"] / 100.0, 2), "recommended_action": next_action},
            next_action=next_action,
        )
        return decision

    def _read_broker_truth(self, mode: str) -> Tuple[float, float, float, int, bool, str, List[Dict[str, Any]]]:
        capital_available = 0.0; capital_used = 0.0; daily_pnl = 0.0; open_positions = 0; positions: List[Dict[str, Any]] = []
        if self.broker is None:
            return capital_available, capital_used, daily_pnl, open_positions, False, "Broker object unavailable", positions
        try:
            positions = self.broker.positions() or []
            open_positions = sum(1 for p in positions if _f(p.get("quantity")) != 0)
            daily_pnl = sum(_f(p.get("pnl")) for p in positions)
        except Exception as exc:
            return capital_available, capital_used, daily_pnl, open_positions, False, f"positions() failed: {exc!r}", []
        try:
            margins = self.broker.margins() or {}
            equity = margins.get("equity", {}) if isinstance(margins, dict) else {}
            available = equity.get("available", {}) if isinstance(equity, dict) else {}
            utilised = equity.get("utilised", {}) if isinstance(equity, dict) else {}
            capital_available = _f(available.get("cash"), _f(equity.get("net"), 0.0))
            capital_used = _f(utilised.get("debits"), 0.0)
        except Exception as exc:
            return capital_available, capital_used, daily_pnl, open_positions, False, f"margins() failed: {exc!r}", positions
        ok = capital_available > 0 or mode in {"PAPER", "SHADOW", "RESEARCH"}
        return capital_available, capital_used, daily_pnl, open_positions, ok, "", positions

    def _leg_rows(self, legs: List[OptionLeg], instrument: str, strategy: str) -> List[Dict[str, Any]]:
        rows = []
        for leg in legs or []:
            sign = 1.0 if str(getattr(getattr(leg, "transaction", ""), "value", getattr(leg, "transaction", ""))).upper() == "BUY" else -1.0
            qty = abs(_f(getattr(leg, "quantity", 0)))
            price = _f(getattr(leg, "price", 0))
            rows.append({
                "source": "PROPOSED_TRADE", "instrument": instrument or _s(getattr(leg, "instrument", "")), "strategy": strategy,
                "tradingsymbol": _s(getattr(leg, "tradingsymbol", ""), _s(getattr(leg, "symbol_hint", ""))), "expiry": _s(getattr(leg, "expiry", "")),
                "quantity": qty * sign, "abs_quantity": qty, "price": price,
                "net_delta": sign * qty * _f(getattr(leg, "delta", 0.0)), "net_gamma": sign * qty * _f(getattr(leg, "gamma", 0.0)),
                "net_theta": sign * qty * _f(getattr(leg, "theta", 0.0)), "net_vega": sign * qty * _f(getattr(leg, "vega", 0.0)),
                "capital_at_risk": max(price * qty, price * qty * (6.0 if sign < 0 else 1.0)),
            })
        return rows

    def _broker_position_rows(self, positions: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows = []
        for p in positions or []:
            qty = _f(p.get("quantity"))
            if qty == 0:
                continue
            sym = _s(p.get("tradingsymbol") or p.get("symbol"))
            rows.append({
                "source": "BROKER_OPEN_POSITION", "instrument": "BANKNIFTY" if "BANKNIFTY" in sym.upper() else ("NIFTY" if "NIFTY" in sym.upper() else _s(p.get("instrument"))),
                "strategy": "BROKER_POSITION", "tradingsymbol": sym, "expiry": _s(p.get("expiry", "UNKNOWN")), "quantity": qty, "abs_quantity": abs(qty),
                "price": _f(p.get("average_price")), "net_delta": 0.0, "net_gamma": 0.0, "net_theta": 0.0, "net_vega": 0.0,
                "capital_at_risk": abs(qty) * max(_f(p.get("average_price")), 1.0),
            })
        return rows

    def _aggregate_totals(self, rows: List[Dict[str, Any]]) -> Dict[str, float]:
        keys = ["net_delta", "net_gamma", "net_theta", "net_vega", "capital_at_risk"]
        return {k: sum(_f(r.get(k)) for r in rows) for k in keys}

    def _exposure_rows(self, rows: List[Dict[str, Any]], capital: float) -> List[PortfolioExposureRow]:
        groups: Dict[Tuple[str, str], Dict[str, float]] = defaultdict(lambda: defaultdict(float))
        for r in rows:
            for dim, key in (("symbol", r.get("instrument") or "UNKNOWN"), ("expiry", r.get("expiry") or "UNKNOWN"), ("strategy", r.get("strategy") or "UNKNOWN")):
                g = groups[(dim, str(key))]
                for fld in ("net_delta", "net_gamma", "net_theta", "net_vega", "capital_at_risk", "abs_quantity"):
                    g[fld] += _f(r.get(fld))
        total_risk = sum(v.get("capital_at_risk", 0.0) for v in groups.values() if v)
        out = []
        for (dim, key), v in sorted(groups.items()):
            risk = _f(v.get("capital_at_risk"))
            heat = 100.0 * risk / max(capital, 1.0)
            conc = 100.0 * risk / max(total_risk, 1.0)
            status = "HIGH" if heat > self._float("portfolio_risk.warning_heat_pct", 8.0) else "OK"
            out.append(PortfolioExposureRow(dim, key, round(v["net_delta"], 6), round(v["net_gamma"], 8), round(v["net_theta"], 6), round(v["net_vega"], 6), round(risk, 2), round(v["abs_quantity"], 2), round(heat, 2), round(conc, 2), status, f"{dim} exposure uses proposed trade plus broker open positions when available."))
        return out

    def _scenario_rows(self, totals: Dict[str, float], capital: float) -> List[PortfolioScenarioRow]:
        scenarios = [(-2,0),(-1,0),(1,0),(2,0),(0,10),(0,-10),(-2,10),(2,-10)]
        rows = []
        for spot, iv in scenarios:
            pnl = totals["net_delta"] * (spot / 100.0) + 0.5 * totals["net_gamma"] * ((spot / 100.0) ** 2) + totals["net_vega"] * (iv / 100.0)
            loss = max(0.0, -pnl)
            heat_after = 100.0 * loss / max(capital, 1.0)
            status = "DANGER" if heat_after > self._float("portfolio_risk.max_scenario_loss_pct", 5.0) else "OK"
            label = f"Spot {spot:+.0f}% / IV {iv:+.0f}%"
            rows.append(PortfolioScenarioRow(label, float(spot), float(iv), round(pnl,2), round(loss,2), round(heat_after,2), status, "Scenario uses delta/gamma/vega approximation for quick desk risk screening."))
        return rows

    def _estimate_max_loss(self, legs: List[OptionLeg]) -> float:
        buys = sum(_f(getattr(l, "price", 0)) * abs(_f(getattr(l, "quantity", 0))) for l in legs if str(getattr(getattr(l, "transaction", ""), "value", getattr(l, "transaction", ""))).upper() == "BUY")
        sells = sum(_f(getattr(l, "price", 0)) * abs(_f(getattr(l, "quantity", 0))) for l in legs if str(getattr(getattr(l, "transaction", ""), "value", getattr(l, "transaction", ""))).upper() == "SELL")
        short_margin_proxy = sells * self._float("portfolio_risk.short_option_margin_multiplier", 6.0)
        return max(buys, short_margin_proxy, 0.0)

    def _max_concentration(self, rows: List[PortfolioExposureRow], dimension: str) -> float:
        vals = [r.concentration_pct for r in rows if r.dimension == dimension]
        return max(vals) if vals else 0.0

    def _correlated_exposure_pct(self, rows: List[PortfolioExposureRow], capital: float) -> float:
        idx_risk = sum(r.capital_at_risk for r in rows if r.dimension == "symbol" and r.key.upper() in {"NIFTY", "BANKNIFTY", "FINNIFTY", "MIDCPNIFTY"})
        return 100.0 * idx_risk / max(capital, 1.0)

    def _limits(self) -> Dict[str, float]:
        return {
            "max_portfolio_heat_pct": self._float("portfolio_risk.max_portfolio_heat_pct", 12.0),
            "max_same_expiry_concentration_pct": self._float("portfolio_risk.max_same_expiry_concentration_pct", 70.0),
            "max_negative_theta": self._float("portfolio_risk.max_negative_theta", 2500.0),
            "max_abs_gamma": self._float("portfolio_risk.max_abs_gamma", 5.0),
            "max_abs_vega": self._float("portfolio_risk.max_abs_vega", 5000.0),
            "max_correlated_exposure_pct": self._float("portfolio_risk.max_correlated_exposure_pct", 18.0),
            "max_daily_risk_pct": self._float("portfolio_risk.max_daily_risk_pct", 2.0),
            "max_gap_risk_pct": self._float("portfolio_risk.max_gap_risk_pct", 3.0),
            "max_scenario_loss_pct": self._float("portfolio_risk.max_scenario_loss_pct", 5.0),
            "max_new_trade_risk_pct": self._float("portfolio_risk.max_new_trade_risk_pct", 4.0),
        }
