
from __future__ import annotations

from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _first(*values: Any, default: Any = None) -> Any:
    for value in values:
        if value not in (None, "", "None", "null"):
            return value
    return default


def _upper(value: Any, default: str = "UNKNOWN") -> str:
    value = str(value if value not in (None, "") else default).strip().upper()
    return value or default


def _record_instrument(row: Mapping[str, Any]) -> str:
    text = " ".join(str(row.get(k, "")) for k in ("instrument", "symbol", "underlying", "message", "trade_id", "decision_id")).upper()
    if "BANKNIFTY" in text:
        return "BANKNIFTY"
    if "NIFTY" in text:
        return "NIFTY"
    return str(_first(row.get("instrument"), row.get("symbol"), row.get("underlying"), default="")).upper()


@dataclass(frozen=True)
class ScannerTemplate:
    name: str
    category: str
    direction: str
    purpose: str
    conditions: List[str]
    preferred_strategies: List[str]
    avoid_when: List[str]
    small_capital_fit: str = "GOOD"
    risk_note: str = "Defined-risk only; final execution still needs risk, liquidity and Telegram gates."

    def to_dict(self) -> Dict[str, Any]:
        d = asdict(self)
        d["conditions"] = " AND ".join(self.conditions)
        d["preferred_strategies"] = ", ".join(self.preferred_strategies)
        d["avoid_when"] = ", ".join(self.avoid_when)
        return d


class PrebuiltScannerLibrary:
    """Professional, option-focused scanner library inspired by no-code scan tools.

    This library only describes/selects setup logic. It never bypasses OptionEdge_AI's
    strategy suitability, small-capital, risk, execution-safety or Telegram approval gates.
    """

    def __init__(self) -> None:
        self.templates = [
            ScannerTemplate("Strong Bullish Trend", "TREND", "BULLISH", "Find strong trend days where pullback entries may be valid.", ["30m trend bullish", "15m trend bullish", "price above VWAP", "higher-high/higher-low intact", "fakeout risk low"], ["bull_call_spread", "bull_put_spread", "debit_spread_momentum"], ["price below VWAP", "trend exhaustion", "event risk"], "EXCELLENT"),
            ScannerTemplate("Strong Bearish Trend", "TREND", "BEARISH", "Find clean bearish trend continuation opportunities.", ["30m trend bearish", "15m trend bearish", "price below VWAP", "lower-high/lower-low intact", "fakeout risk low"], ["bear_put_spread", "bear_call_spread", "debit_spread_momentum"], ["price above VWAP", "sharp reversal candle", "event risk"], "EXCELLENT"),
            ScannerTemplate("VWAP Pullback", "PULLBACK", "BOTH", "Find healthy pullbacks inside trend instead of random lunch chop.", ["trend day active", "pullback holds VWAP/support", "5m entry candle confirms", "option spread acceptable"], ["bull_call_spread", "bear_put_spread", "defined_risk_credit_spread"], ["VWAP broken with volume", "wide bid/ask", "low MTF score"], "EXCELLENT"),
            ScannerTemplate("CPR Breakout", "BREAKOUT", "BOTH", "Track CPR/range breakout with confirmation and risk cap.", ["price breaks CPR/range", "volume expansion", "retest confirmation", "OI confirms direction"], ["debit_spread_momentum", "bull_call_spread", "bear_put_spread"], ["failed retest", "fakeout risk high", "lunch noise"], "GOOD"),
            ScannerTemplate("OI Long Build-up", "OPTION_CHAIN", "BULLISH", "Confirm bullish price action with OI and premium participation.", ["price up", "OI up", "call premium supports move", "put support shifting higher"], ["bull_call_spread", "bull_put_spread"], ["premium overpriced", "OI divergence", "thin depth"], "GOOD"),
            ScannerTemplate("OI Short Build-up", "OPTION_CHAIN", "BEARISH", "Confirm bearish price action with OI and premium participation.", ["price down", "OI up", "put premium supports move", "call resistance shifting lower"], ["bear_put_spread", "bear_call_spread"], ["premium overpriced", "OI divergence", "thin depth"], "GOOD"),
            ScannerTemplate("Option Premium Momentum", "PREMIUM", "BOTH", "Find options where premium momentum is strong enough to offset theta/spread risk.", ["premium momentum strong", "spread acceptable", "volume/OI sufficient", "underlying aligned"], ["debit_spread_momentum", "bull_call_spread", "bear_put_spread"], ["theta too high", "no underlying momentum", "illiquid option"], "GOOD"),
            ScannerTemplate("High Volume Breakout", "VOLUME", "BOTH", "Spot high-volume range expansion with confirmation.", ["range expansion", "volume spike", "close beyond level", "next candle confirms"], ["debit_spread_momentum", "defined_risk_directional_spread"], ["wick rejection", "no retest", "wide spread"], "MEDIUM"),
            ScannerTemplate("Range Compression", "RANGE", "NEUTRAL", "Detect compression before expansion or premium-decay setups.", ["low realized range", "clear OI walls", "IV/RV favorable", "no event risk"], ["iron_condor_if_capital_allows", "expiry_pinning", "wait_for_breakout"], ["small capital margin stress", "event risk", "range break"], "LIMITED"),
            ScannerTemplate("Fakeout Risk Scanner", "RISK", "WARNING", "Warn when direction exists but fakeout risk is too high.", ["large wick", "conflicting MTF", "low follow-through", "opposite OI signal"], ["NO_TRADE", "WAIT"], ["confirmed retest", "strong trend day"], "SAFETY"),
            ScannerTemplate("Small Capital Safe Setup", "CAPITAL", "BOTH", "Only surface setups that fit limited capital and defined-risk rules.", ["defined risk", "low required margin", "liquid option", "risk-to-capital within limit", "no averaging"], ["bull_call_spread", "bear_put_spread", "controlled_credit_spread"], ["undefined risk", "margin-heavy", "premium too expensive"], "EXCELLENT"),
        ]

    def rows(self) -> List[Dict[str, Any]]:
        return [t.to_dict() for t in self.templates]


class CustomScannerRuleEvaluator:
    """No-code style condition evaluator for dashboard-created scanner ideas.

    It intentionally supports a safe, small grammar instead of arbitrary Python:
    - condition keys are facts extracted from decision/candidate/chart rows
    - operators are =, !=, >, >=, <, <=, contains
    """

    DEFAULT_RULES = [
        {
            "name": "MTF Bullish Pullback Approval Candidate",
            "if": "30m trend = bullish AND 15m trend = bullish AND price above VWAP AND trade quality > adaptive threshold",
            "then": "show as bullish opportunity",
            "status": "TEMPLATE_READY",
            "small_capital_guard": "defined-risk strategy only",
        },
        {
            "name": "MTF Bearish Pullback Approval Candidate",
            "if": "30m trend = bearish AND 15m trend = bearish AND price below VWAP AND trade quality > adaptive threshold",
            "then": "show as bearish opportunity",
            "status": "TEMPLATE_READY",
            "small_capital_guard": "defined-risk strategy only",
        },
        {
            "name": "Block Expensive Option Buy",
            "if": "premium expensive AND momentum weak",
            "then": "reject option buying and wait",
            "status": "SAFETY_RULE",
            "small_capital_guard": "protect capital",
        },
    ]

    def rows(self) -> List[Dict[str, Any]]:
        return list(self.DEFAULT_RULES)


class TechnicalSummaryEngine:
    def summarize(self, instrument: str, decisions: Sequence[Mapping[str, Any]], candidates: Sequence[Mapping[str, Any]], chart_events: Sequence[Mapping[str, Any]], predictions: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        latest_decision = self._latest(decisions)
        latest_candidate = self._latest(candidates)
        latest_chart = self._latest(chart_events)
        latest_prediction = self._latest(predictions)
        direction = _upper(_first(latest_decision.get("final_direction"), latest_candidate.get("final_direction"), latest_chart.get("final_direction"), latest_prediction.get("market_move_bias"), latest_prediction.get("next_candle_bias"), default="UNKNOWN"))
        score = _safe_float(_first(latest_decision.get("trade_quality_score"), latest_decision.get("trade_intelligence_pre_score"), latest_candidate.get("trade_quality_score"), latest_candidate.get("trade_intelligence_pre_score"), latest_chart.get("chart_score"), default=0.0))
        mtf = _safe_float(_first(latest_decision.get("mtf_gate_score"), latest_candidate.get("mtf_gate_score"), default=0.0))
        risk = "LOW" if score >= 75 and mtf >= 65 else "MEDIUM" if score >= 60 else "HIGH"
        return {
            "instrument": instrument or "ALL",
            "trend": direction,
            "momentum": "STRONG" if score >= 75 else "BUILDING" if score >= 60 else "WEAK/WAIT",
            "vwap": _first(latest_decision.get("vwap_status"), latest_candidate.get("vwap_status"), default="Not available"),
            "rsi": _first(latest_decision.get("rsi_context"), latest_candidate.get("rsi_context"), default="Not available"),
            "volume": _first(latest_decision.get("volume_context"), latest_candidate.get("volume_context"), default="Needs live volume feed"),
            "oi": _first(latest_decision.get("oi_context"), latest_candidate.get("oi_context"), latest_candidate.get("chain_intelligence"), default="Needs option-chain snapshot"),
            "risk": risk,
            "trade_quality_score": round(score, 2),
            "mtf_gate_score": round(mtf, 2),
            "best_action": self._action(score, mtf, direction),
            "reason": _first(latest_decision.get("human_explanation"), latest_candidate.get("human_explanation"), latest_decision.get("primary_reject_reason"), default="Waiting for complete scan/decision evidence."),
        }

    def _action(self, score: float, mtf: float, direction: str) -> str:
        if direction in {"UNKNOWN", "NEUTRAL", "CONFLICT"}:
            return "No action. Wait for clear direction."
        if score >= 75 and mtf >= 65:
            return "Setup can move to risk/capital/Telegram approval gates."
        if score >= 60:
            return "Watch. Wait for candle confirmation or better MTF score."
        return "No action. Current setup is not clean enough."

    def _latest(self, rows: Sequence[Mapping[str, Any]]) -> Mapping[str, Any]:
        if not rows:
            return {}
        return max(rows, key=lambda r: str(_first(r.get("timestamp"), r.get("logged_at"), r.get("entry_time"), default="")))


class StrategyDiscoveryEngine:
    SMALL_CAPITAL_BLOCKED = {"short_straddle", "short_strangle", "delta_neutral_short_straddle", "delta_neutral_short_strangle", "naked_call", "naked_put", "ratio_spread", "gamma_scalping"}
    DEFINED_RISK = {"bull_call_spread", "bear_put_spread", "bull_put_spread", "bear_call_spread", "debit_spread_momentum", "iron_condor", "iron_fly"}

    def discover(self, candidates: Sequence[Mapping[str, Any]], summary: Mapping[str, Any]) -> Dict[str, List[Dict[str, Any]]]:
        rows: List[Dict[str, Any]] = []
        for c in candidates[-250:]:
            strategy = str(_first(c.get("selected_strategy"), c.get("candidate_strategy"), c.get("strategy"), c.get("profile.name"), default="UNKNOWN"))
            score = _safe_float(_first(c.get("final_trade_score"), c.get("score"), c.get("normalized_score"), default=0.0))
            quality = _safe_float(_first(c.get("trade_quality_score"), c.get("trade_intelligence_pre_score"), default=0.0))
            risk_type = str(_first(c.get("risk_type"), c.get("profile.risk_type"), default="DEFINED_RISK"))
            status = str(_first(c.get("eligibility_status"), c.get("status"), default="CANDIDATE"))
            small_ok = strategy not in self.SMALL_CAPITAL_BLOCKED and (strategy in self.DEFINED_RISK or "DEFINED" in risk_type.upper())
            action = "WATCH" if quality < 75 else "READY_FOR_RISK_GATE"
            if not small_ok:
                action = "AVOID_SMALL_CAPITAL"
            rows.append({
                "strategy": strategy,
                "score": round(score, 2),
                "trade_quality": round(quality, 2),
                "status": status,
                "risk_type": risk_type,
                "small_capital_suitability": "GOOD" if small_ok else "AVOID",
                "action": action,
                "reason": _first(c.get("human_explanation"), c.get("primary_reject_reason"), c.get("reasons"), default="Candidate evidence"),
            })
        if not rows:
            direction = _upper(summary.get("trend"))
            rows = self._fallback_for_direction(direction)
        ranked = sorted(rows, key=lambda r: (r["small_capital_suitability"] == "GOOD", _safe_float(r.get("trade_quality")), _safe_float(r.get("score"))), reverse=True)
        best = [r for r in ranked if r.get("small_capital_suitability") == "GOOD"][:8]
        avoid = [r for r in ranked if r.get("small_capital_suitability") != "GOOD"][:8]
        if not avoid:
            avoid = [
                {"strategy": "Short Straddle", "action": "AVOID_SMALL_CAPITAL", "reason": "Undefined risk and high margin.", "small_capital_suitability": "AVOID"},
                {"strategy": "Expensive ATM Option Buy", "action": "AVOID_WITHOUT_MOMENTUM", "reason": "Theta/spread risk can damage small capital.", "small_capital_suitability": "AVOID"},
            ]
        return {"best": best, "avoid": avoid, "all": ranked[:50]}

    def _fallback_for_direction(self, direction: str) -> List[Dict[str, Any]]:
        if direction == "BEARISH":
            names = ["bear_put_spread", "bear_call_spread"]
        elif direction == "BULLISH":
            names = ["bull_call_spread", "bull_put_spread"]
        else:
            names = ["wait_for_setup", "small_capital_safe_setup"]
        return [{"strategy": n, "score": 0, "trade_quality": 0, "status": "WAITING_FOR_SCAN", "risk_type": "DEFINED_RISK", "small_capital_suitability": "GOOD", "action": "WAIT", "reason": "No live candidate rows found yet."} for n in names]


class StrategyBuilderBacktestWorkbench:
    def default_builder(self) -> List[Dict[str, Any]]:
        return [
            {"field": "Instrument", "value": "NIFTY / BANKNIFTY", "purpose": "Select what to scan/backtest."},
            {"field": "Timeframe", "value": "5m entry with 15m/30m context", "purpose": "Avoid trading against higher timeframe."},
            {"field": "View", "value": "Bullish / Bearish / Sideways", "purpose": "Choose scanner direction."},
            {"field": "Entry", "value": "VWAP pullback + candle confirmation + option liquidity", "purpose": "Prevent random entries."},
            {"field": "Exit", "value": "Target/SL/trailing/partial booking", "purpose": "Protect profit after entry."},
            {"field": "Capital Mode", "value": "Small capital defined-risk only", "purpose": "Keep max loss controlled."},
        ]

    def readiness_rows(
        self,
        *,
        instrument: str,
        decisions: Sequence[Mapping[str, Any]],
        candidates: Sequence[Mapping[str, Any]],
        data: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> List[Dict[str, Any]]:
        latest_decision = decisions[-1] if decisions else {}
        latest_candidate = candidates[-1] if candidates else {}
        quote_rows = list(data.get("option_quotes", [])) + list(data.get("option_quote_snapshot", [])) + list(data.get("data_truth_legs", []))
        chain_rows = list(data.get("live_option_chain_summary", [])) + list(data.get("option_chain", [])) + list(data.get("option_chain_snapshot", []))
        symbol_rows = list(data.get("instrument_master_freshness", [])) + list(data.get("strike_selection", [])) + list(data.get("trade_legs", []))
        risk_rows = list(data.get("risk_controls", [])) + list(data.get("capital_events", []))
        mtf_rows = list(data.get("technical_summary", [])) + list(data.get("chart_events", [])) + list(decisions)
        data_source = self._latest_source(quote_rows + chain_rows + list(data.get("data_truth", [])))
        rows = [
            self._readiness_row(
                "Selected Symbol Filter",
                "READY" if str(instrument or "").upper() in {"NIFTY", "BANKNIFTY", "ALL"} else "BLOCKED",
                instrument or "ALL",
                "Dashboard and scanner rows are scoped by selected symbol.",
                "symbol_filter",
            ),
            self._readiness_row(
                "Live Data Readiness",
                self._published_status(quote_rows, ready="PUBLISHED", missing="NOT_PUBLISHED"),
                f"{len(quote_rows)} quote/depth row(s)",
                "Uses published quote/depth rows only; no dashboard fetch is triggered.",
                "live_data",
            ),
            self._readiness_row(
                "Symbol Resolution",
                self._symbol_status(symbol_rows),
                f"{len(symbol_rows)} symbol/leg row(s)",
                "Broker symbol and token evidence must be prebuilt before scan/trade evaluation.",
                "symbol_resolution",
            ),
            self._readiness_row(
                "Selected-Leg Executable",
                self._selected_leg_status(quote_rows + symbol_rows),
                self._selected_leg_detail(quote_rows + symbol_rows),
                "Requires real bid, ask and depth. LTP is not accepted as executable price.",
                "selected_leg",
            ),
            self._readiness_row(
                "Option-Chain Coverage",
                self._published_status(chain_rows, ready="PUBLISHED", missing="NOT_PUBLISHED"),
                f"{len(chain_rows)} chain row(s)",
                "Full-chain gaps degrade analysis; selected-leg truth decides execution safety.",
                "option_chain",
            ),
            self._readiness_row(
                "MTF Readiness",
                self._mtf_status(mtf_rows),
                self._mtf_detail(mtf_rows),
                "Missing required MTF blocks only when the published gate marks it hard-blocking.",
                "mtf",
            ),
            self._readiness_row(
                "Risk Readiness",
                self._risk_status(risk_rows, latest_decision),
                self._risk_detail(risk_rows, latest_decision),
                "Strategy approval is not order permission; risk remains a separate gate.",
                "risk",
            ),
            self._readiness_row(
                "Trade Eligibility",
                self._trade_eligibility_status(latest_decision, latest_candidate),
                self._trade_eligibility_detail(latest_decision, latest_candidate),
                "Execution eligibility and dashboard analysis availability are shown separately.",
                "trade_eligibility",
            ),
            self._readiness_row(
                "Data Source",
                "PUBLISHED" if data_source else "NOT_PUBLISHED",
                data_source or "No source row for selected filter",
                "Source is live, replay, cache, or repair only when published by upstream runtime.",
                "data_source",
            ),
        ]
        return rows

    def latency_rows(
        self,
        *,
        decisions: Sequence[Mapping[str, Any]],
        data: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> List[Dict[str, Any]]:
        rows = list(data.get("decision_latency", [])) + list(data.get("scan_performance", [])) + list(data.get("observability_events", []))
        latest = rows[-1] if rows else (decisions[-1] if decisions else {})
        if not latest:
            return [{
                "layer": "Latency",
                "status": "NOT_PUBLISHED",
                "latency_ms": "",
                "source": "No latency row for selected filter",
                "risk": "Dashboard can analyze existing rows only.",
            }]
        mapping = [
            ("snapshot_read_ms", "snapshot_read_ms", "snapshot_fetch_ms"),
            ("readiness_gate_ms", "readiness_gate_ms", "data_quality_ms"),
            ("strategy_ms", "strategy_ms", "strategy_factory_ms"),
            ("risk_gate_ms", "risk_gate_ms", "risk_approval_ms"),
            ("order_intent_ms", "order_intent_ms", "order_plan_ms"),
            ("total_hot_path_ms", "total_hot_path_ms", "total_decision_ms"),
            ("dashboard_queue_lag", "dashboard_queue_lag", "post_decision_event_queue_lag_ms"),
            ("repair_queue_lag", "repair_queue_lag", "repair_queue_lag_ms"),
        ]
        out: List[Dict[str, Any]] = []
        for label, primary, fallback in mapping:
            value = _first(latest.get(primary), latest.get(fallback), default="")
            if value in (None, ""):
                continue
            out.append({
                "layer": label,
                "status": "PUBLISHED",
                "latency_ms": value,
                "source": _first(latest.get("source"), latest.get("stage"), latest.get("status"), default="published_latency"),
                "risk": "OK" if _safe_float(value, 0.0) < 1500 else "CHECK_SLOW_LAYER",
            })
        return out or [{
            "layer": "Latency",
            "status": "PUBLISHED_NO_LAYER_COLUMNS",
            "latency_ms": "",
            "source": _first(latest.get("source"), latest.get("status"), default="published row"),
            "risk": "Add per-layer latency columns to scan output.",
        }]

    def backtest_results(self, reports: Sequence[Mapping[str, Any]], trades: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for r in reports[-80:]:
            out.append({
                "name": _first(r.get("name"), r.get("strategy"), default="Replay Report"),
                "trades": _first(r.get("trades"), r.get("total_trades"), default=""),
                "wins": _first(r.get("wins"), default=""),
                "losses": _first(r.get("losses"), default=""),
                "win_rate_pct": _first(r.get("win_rate_pct"), default=""),
                "average_gain": _first(r.get("average_gain"), r.get("avg_win"), default=""),
                "average_loss": _first(r.get("average_loss"), r.get("avg_loss"), default=""),
                "max_drawdown": _first(r.get("max_drawdown"), default=""),
                "profit_factor": _first(r.get("profit_factor"), default=""),
                "best_time_window": _first(r.get("best_time_window"), default=""),
                "worst_time_window": _first(r.get("worst_time_window"), default=""),
                "best_strategy": _first(r.get("best_strategy"), r.get("strategy"), default=""),
                "small_capital_suitability": _first(r.get("small_capital_suitability"), default="Needs option-premium replay"),
            })
        if not out:
            pnl = [_safe_float(t.get("net_pnl")) for t in trades if str(t.get("status", "")).upper() in {"CLOSED", "EXITED"}]
            wins = [p for p in pnl if p > 0]
            losses = [p for p in pnl if p < 0]
            out.append({
                "name": "No strategy backtest report yet",
                "trades": len(pnl),
                "wins": len(wins),
                "losses": len(losses),
                "win_rate_pct": round(len(wins) / len(pnl) * 100, 2) if pnl else 0,
                "average_gain": round(sum(wins) / len(wins), 2) if wins else 0,
                "average_loss": round(sum(losses) / len(losses), 2) if losses else 0,
                "max_drawdown": "Needs replay data",
                "profit_factor": round(sum(wins) / abs(sum(losses)), 3) if losses else (999 if wins else 0),
                "best_time_window": "Collect intraday replay evidence",
                "worst_time_window": "Collect intraday replay evidence",
                "small_capital_suitability": "Use Paper first",
            })
        return out

    def _readiness_row(self, layer: str, status: str, evidence: Any, purpose: str, gate: str) -> Dict[str, Any]:
        return {
            "layer": layer,
            "status": status,
            "evidence": evidence,
            "gate": gate,
            "purpose": purpose,
            "analysis_available": "YES",
            "trade_eligible_input": "YES" if status in {"READY", "PASS", "PUBLISHED", "ELIGIBLE", "WARN"} else "NO",
        }

    def _published_status(self, rows: Sequence[Mapping[str, Any]], *, ready: str, missing: str) -> str:
        return ready if rows else missing

    def _symbol_status(self, rows: Sequence[Mapping[str, Any]]) -> str:
        if not rows:
            return "NOT_PUBLISHED"
        text = " ".join(str(_first(r.get("tradingsymbol"), r.get("instrument_token"), r.get("status"), r.get("reason"), default="")) for r in rows).upper()
        if "MISSING" in text or "FAILED" in text or "NOT FOUND" in text:
            return "BLOCKED"
        if "WARN" in text or "STALE" in text:
            return "WARN"
        return "READY"

    def _selected_leg_status(self, rows: Sequence[Mapping[str, Any]]) -> str:
        if not rows:
            return "NOT_PUBLISHED"
        executable = 0
        invalid = 0
        for row in rows:
            bid = _safe_float(_first(row.get("bid"), row.get("best_bid"), row.get("buy_price"), default=0.0))
            ask = _safe_float(_first(row.get("ask"), row.get("best_ask"), row.get("sell_price"), default=0.0))
            bid_qty = _safe_float(_first(row.get("bid_qty"), row.get("best_bid_qty"), row.get("buy_qty"), default=0.0))
            ask_qty = _safe_float(_first(row.get("ask_qty"), row.get("best_ask_qty"), row.get("sell_qty"), default=0.0))
            status = str(_first(row.get("status"), row.get("depth_status"), row.get("executable_status"), default="")).upper()
            if bid > 0 and ask > 0 and bid <= ask and bid_qty > 0 and ask_qty > 0:
                executable += 1
            elif any(x in status for x in ("INVALID", "MISSING", "STALE", "BLOCK")):
                invalid += 1
        if executable:
            return "READY"
        if invalid:
            return "BLOCKED"
        return "NOT_PUBLISHED"

    def _selected_leg_detail(self, rows: Sequence[Mapping[str, Any]]) -> str:
        if not rows:
            return "No selected-leg bid/ask/depth row published."
        symbols = [
            str(_first(r.get("tradingsymbol"), r.get("symbol"), r.get("instrument"), default=""))
            for r in rows
            if _first(r.get("tradingsymbol"), r.get("symbol"), r.get("instrument"), default="")
        ]
        return f"{len(rows)} row(s); symbols: {', '.join(list(dict.fromkeys(symbols))[:4]) or 'not published'}"

    def _mtf_status(self, rows: Sequence[Mapping[str, Any]]) -> str:
        if not rows:
            return "NOT_PUBLISHED"
        text = " ".join(str(_first(r.get("mtf_status"), r.get("mtf_readiness"), r.get("reason"), r.get("primary_reject_reason"), default="")) for r in rows).upper()
        if "REQUIRED" in text and "MISSING" in text:
            return "BLOCKED"
        if "MISSING" in text or "DEGRADED" in text or "WARN" in text:
            return "WARN"
        score = max((_safe_float(_first(r.get("mtf_gate_score"), r.get("mtf_alignment_score"), default=0.0)) for r in rows), default=0.0)
        return "READY" if score >= 60 else "WARN"

    def _mtf_detail(self, rows: Sequence[Mapping[str, Any]]) -> str:
        if not rows:
            return "No MTF row published."
        latest = rows[-1]
        return str(_first(latest.get("mtf_status"), latest.get("mtf_readiness"), latest.get("mtf_gate_score"), latest.get("primary_reject_reason"), default=f"{len(rows)} MTF/source row(s)"))

    def _risk_status(self, rows: Sequence[Mapping[str, Any]], latest_decision: Mapping[str, Any]) -> str:
        if rows:
            text = " ".join(str(_first(r.get("status"), r.get("approved"), r.get("reason"), default="")) for r in rows).upper()
            if "BLOCK" in text or "FALSE" in text or "REJECT" in text:
                return "BLOCKED"
            if "WARN" in text or "CHECK" in text:
                return "WARN"
            return "READY"
        if latest_decision:
            reason = str(_first(latest_decision.get("primary_reject_reason"), latest_decision.get("reasons"), default="")).upper()
            if "RISK" in reason or "LOSS" in reason or "CAPITAL" in reason:
                return "BLOCKED"
        return "NOT_PUBLISHED"

    def _risk_detail(self, rows: Sequence[Mapping[str, Any]], latest_decision: Mapping[str, Any]) -> str:
        if rows:
            latest = rows[-1]
            return str(_first(latest.get("reason"), latest.get("status"), latest.get("approved"), default=f"{len(rows)} risk row(s)"))
        return str(_first(latest_decision.get("primary_reject_reason"), default="No risk row published."))

    def _trade_eligibility_status(self, latest_decision: Mapping[str, Any], latest_candidate: Mapping[str, Any]) -> str:
        text = str(_first(latest_decision.get("status"), latest_decision.get("final_action"), latest_candidate.get("status"), default="")).upper()
        if text in {"APPROVED", "EXECUTED", "TRADE"}:
            return "ELIGIBLE"
        if any(x in text for x in ("NO_TRADE", "REJECT", "BLOCK")):
            return "BLOCKED"
        return "ANALYSIS_ONLY"

    def _trade_eligibility_detail(self, latest_decision: Mapping[str, Any], latest_candidate: Mapping[str, Any]) -> str:
        row = latest_decision or latest_candidate
        if not row:
            return "No decision/candidate row published."
        return str(_first(row.get("primary_reject_reason"), row.get("human_explanation"), row.get("reason"), row.get("status"), default="Published decision row available."))

    def _latest_source(self, rows: Sequence[Mapping[str, Any]]) -> str:
        if not rows:
            return ""
        latest = rows[-1]
        return str(_first(latest.get("source_type"), latest.get("source"), latest.get("data_source"), latest.get("quote_timestamp_source"), default="published"))


class VirtualDeploymentEngine:
    def rows(self, deployments: Sequence[Mapping[str, Any]], decisions: Sequence[Mapping[str, Any]], trades: Sequence[Mapping[str, Any]]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for d in deployments[-100:]:
            out.append(dict(d))
        if not out:
            latest = decisions[-1] if decisions else {}
            out.append({
                "strategy": _first(latest.get("selected_strategy"), latest.get("strategy"), default="No active paper deployment"),
                "mode": "PAPER",
                "current_signal": _first(latest.get("status"), latest.get("final_action"), default="WAITING"),
                "last_signal": _first(latest.get("status"), default="No decision yet"),
                "reason": _first(latest.get("human_explanation"), latest.get("primary_reject_reason"), default="Waiting for market scan."),
                "virtual_pnl": round(sum(_safe_float(t.get("net_pnl")) for t in trades), 2) if trades else 0,
                "missed_opportunity": _first(latest.get("missed_opportunity"), latest.get("move_after_rejection"), default="Needs replay evidence"),
                "next_action": "Deploy paper only after backtest/reference check and small-capital rules pass.",
            })
        return out


class ScannerToTradeWorkflowEngine:
    def workflow(self, summary: Mapping[str, Any], discovery: Mapping[str, List[Dict[str, Any]]], latest_decision: Mapping[str, Any]) -> List[Dict[str, Any]]:
        best = (discovery.get("best") or [{}])[0]
        decision_status = _upper(_first(latest_decision.get("status"), latest_decision.get("final_action"), default="WAIT"))
        steps = [
            ("Live Scanner", "PASS" if summary.get("trend") not in {"UNKNOWN", "NEUTRAL"} else "WAIT", f"Direction: {summary.get('trend')}"),
            ("Technical Summary", "PASS" if _safe_float(summary.get("trade_quality_score")) >= 60 else "WAIT", summary.get("best_action", "Waiting")),
            ("Strategy Match", "PASS" if best.get("strategy") else "WAIT", f"Best: {best.get('strategy','WAIT')}; Small capital: {best.get('small_capital_suitability','UNKNOWN')}"),
            ("Risk / Capital Check", "PASS" if best.get("small_capital_suitability") == "GOOD" else "BLOCK", "No naked selling, no averaging, no over-risk."),
            ("Backtest Quick Check", "WAIT", "Use Strategy Builder + Backtest before live deployment when enough data exists."),
            ("Paper Deploy / Live Approval", "WAIT" if decision_status not in {"APPROVED", "EXECUTED"} else "READY", "Telegram YES/NO gate remains mandatory when enabled."),
            ("Position Monitoring", "WAIT", "Exit Intelligence manages partial booking, trailing SL and reversal warnings."),
        ]
        return [{"step": i + 1, "name": name, "status": status, "details": details} for i, (name, status, details) in enumerate(steps)]


class ActionableTelegramPreview:
    def preview(self, summary: Mapping[str, Any], discovery: Mapping[str, List[Dict[str, Any]]], latest_decision: Mapping[str, Any]) -> List[Dict[str, Any]]:
        best = (discovery.get("best") or [{}])[0]
        risk = _first(latest_decision.get("max_loss"), latest_decision.get("risk_amount"), default="Risk engine output required")
        reward = _first(latest_decision.get("expected_reward"), latest_decision.get("target_reward"), default="Target engine output required")
        confidence = _first(latest_decision.get("final_score"), latest_decision.get("trade_quality_score"), summary.get("trade_quality_score"), default="")
        return [{
            "telegram_message_preview": f"{summary.get('instrument','NIFTY')} {best.get('strategy','WAIT')} detected | Risk: {risk} | Reward: {reward} | Confidence: {confidence} | YES = execute | NO = skip",
            "instrument": summary.get("instrument"),
            "strategy": best.get("strategy", "WAIT"),
            "risk": risk,
            "reward": reward,
            "confidence": confidence,
            "reason": summary.get("reason", "Scanner-to-trade workflow evidence."),
            "approval_gate": "Telegram YES/NO confirmation before PAPER/LIVE execution when enabled.",
        }]


class ScannerStrategyWorkbench:
    """Combines scanner library, strategy discovery, backtest, virtual deploy and workflow pages."""

    def __init__(self, config: Optional[Dict[str, Any]] = None) -> None:
        self.config = config or {}
        self.library = PrebuiltScannerLibrary()
        self.custom = CustomScannerRuleEvaluator()
        self.technical = TechnicalSummaryEngine()
        self.discovery = StrategyDiscoveryEngine()
        self.builder = StrategyBuilderBacktestWorkbench()
        self.virtual = VirtualDeploymentEngine()
        self.workflow = ScannerToTradeWorkflowEngine()
        self.telegram = ActionableTelegramPreview()

    def build_dashboard_pages(
        self,
        *,
        instrument: str,
        decisions: Sequence[Mapping[str, Any]],
        candidates: Sequence[Mapping[str, Any]],
        chart_events: Sequence[Mapping[str, Any]],
        predictions: Sequence[Mapping[str, Any]],
        scanner_events: Sequence[Mapping[str, Any]],
        backtest_reports: Sequence[Mapping[str, Any]],
        trades: Sequence[Mapping[str, Any]],
        data: Mapping[str, Sequence[Mapping[str, Any]]],
    ) -> Dict[str, Any]:
        inst = instrument or "ALL"
        technical_summary = self.technical.summarize(inst, decisions, candidates, chart_events, predictions)
        discovery = self.discovery.discover(candidates, technical_summary)
        latest_decision = decisions[-1] if decisions else {}
        live_rows = self._live_scanner_rows(inst, scanner_events, technical_summary, discovery)
        builder_readiness = self.builder.readiness_rows(
            instrument=inst,
            decisions=decisions,
            candidates=candidates,
            data=data,
        )
        builder_latency = self.builder.latency_rows(decisions=decisions, data=data)
        return {
            "live_market_scanner": {"summary": [technical_summary], "opportunities": live_rows, "raw_scanner_events": list(scanner_events)[-150:]},
            "prebuilt_scanner_library": {"templates": self.library.rows()},
            "custom_scanner_builder": {"rules": self.custom.rows(), "latest_fact_sheet": [technical_summary]},
            "technical_summary": {"summary": [technical_summary], "chart_events": list(chart_events)[-120:], "predictions": list(predictions)[-120:]},
            "strategy_discovery": {"best": discovery["best"], "avoid": discovery["avoid"], "all": discovery["all"]},
            "strategy_builder_backtest": {"builder": self.builder.default_builder(), "readiness": builder_readiness, "latency": builder_latency, "results": self.builder.backtest_results(backtest_reports, trades)},
            "virtual_deployment": {"deployments": self.virtual.rows(data.get("virtual_deployments", []), decisions, trades)},
            "telegram_actionable_execution": {"preview": self.telegram.preview(technical_summary, discovery, latest_decision)},
            "backtest_result_table": {"results": self.builder.backtest_results(backtest_reports, trades)},
            "scanner_to_trade_workflow": {"workflow": self.workflow.workflow(technical_summary, discovery, latest_decision)},
        }

    def _live_scanner_rows(self, inst: str, scanner_events: Sequence[Mapping[str, Any]], summary: Mapping[str, Any], discovery: Mapping[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for e in list(scanner_events)[-150:]:
            rows.append({
                "symbol": _record_instrument(e) or inst,
                "direction": _first(e.get("final_direction"), e.get("direction"), default=summary.get("trend")),
                "setup": _first(e.get("setup"), e.get("signal_type"), e.get("pattern"), default="Scanner Signal"),
                "score": _first(e.get("opportunity_score"), e.get("score"), e.get("confidence"), default=""),
                "risk": _first(e.get("risk"), e.get("risk_level"), default=summary.get("risk")),
                "strategy": _first(e.get("strategy"), e.get("selected_strategy"), default=(discovery.get("best") or [{}])[0].get("strategy", "WAIT")),
                "action": _first(e.get("action"), default="Watch / Approve only after risk and Telegram gates"),
                "reason": _first(e.get("reason"), e.get("message"), default=summary.get("reason")),
            })
        if not rows:
            rows.append({
                "symbol": inst,
                "direction": summary.get("trend"),
                "setup": "Technical Summary Based Opportunity",
                "score": summary.get("trade_quality_score"),
                "risk": summary.get("risk"),
                "strategy": (discovery.get("best") or [{}])[0].get("strategy", "WAIT"),
                "action": summary.get("best_action"),
                "reason": summary.get("reason"),
            })
        return rows
