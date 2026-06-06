from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from optionedge_ai.data.mtf_candle_builder import MTFCandleBuilder
from optionedge_ai.backtesting.real_option_premium_replay_engine import RealOptionPremiumReplayEngine
from optionedge_ai.backtesting.kite_historical_data_fetcher import KiteHistoricalDataFetcher
from optionedge_ai.backtesting.production_equivalent_backtest_engine import ProductionEquivalentBacktestEngine
from optionedge_ai.backtesting.loss_reason_attribution_engine import LossReasonAttributionEngine


def _f(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


def _dt(v: Any) -> Optional[datetime]:
    if isinstance(v, datetime):
        return v
    if v is None:
        return None
    s = str(v).strip().replace("Z", "+00:00")
    if not s:
        return None
    for fmt in (None, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d-%m-%Y %H:%M:%S", "%d-%m-%Y %H:%M"):
        try:
            return datetime.fromisoformat(s) if fmt is None else datetime.strptime(s, fmt)
        except Exception:
            pass
    return None


def _normalize_date(value: Any) -> str:
    """Return YYYY-MM-DD from dashboard date input without guessing ambiguous formats."""
    raw = str(value or "").strip()
    if not raw:
        return ""
    # Browser date inputs send YYYY-MM-DD. Some old dashboard labels used DD-MM-YYYY.
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%Y/%m/%d", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw[:10], fmt).date().isoformat()
        except Exception:
            pass
    try:
        return datetime.fromisoformat(raw[:10]).date().isoformat()
    except Exception:
        return raw[:10]


def _normalize_instrument(value: Any) -> str:
    s = str(value or "NIFTY").strip().upper().replace(" ", "")
    if s in {"BANKNIFTY", "NIFTYBANK", "NIFTYBANKINDEX"}:
        return "BANKNIFTY"
    return "NIFTY"


@dataclass
class ReplayConfig:
    lot_size: int = 50
    small_capital: bool = True
    max_trades: int = 3
    risk_points: float = 28.0
    target_points: float = 55.0
    trailing_points: float = 26.0
    brokerage_cost: float = 80.0
    delta_proxy: float = 0.52
    start_time: time = time(9, 15)
    end_time: time = time(15, 20)


class DatewiseReplayBacktestService:
    """Date-wise NIFTY/BANKNIFTY replay for dashboard research.

    This is intentionally conservative: it does not fabricate option-chain or
    option-premium candles. If only index candles are available, it produces an
    *index-proxy* P&L estimate and marks the report accordingly. Exact option P&L
    requires historical option candles/chain snapshots from Kite or imported CSV.
    """

    REQUIRED_COLUMNS = {"open", "high", "low", "close"}

    def __init__(self, historical_dir: str = "data/historical", output_dir: str = "data/reports/backtesting", historical_fetcher: KiteHistoricalDataFetcher | None = None):
        self.historical_dir = Path(historical_dir)
        self.output_dir = Path(output_dir)
        self.historical_fetcher = historical_fetcher
        self.builder = MTFCandleBuilder()
        self.option_replay = RealOptionPremiumReplayEngine(historical_dir, output_dir, historical_fetcher=historical_fetcher)
        self.production_backtest = ProductionEquivalentBacktestEngine(historical_dir)
        self.loss_attribution = LossReasonAttributionEngine()

    def run(self, instrument: str, date: str, config: Optional[ReplayConfig] = None) -> Dict[str, Any]:
        cfg = config or ReplayConfig()
        instrument = _normalize_instrument(instrument)
        date = _normalize_date(date)
        rows, source = self._load_1m_csv(instrument, date)
        if not rows:
            return self._no_data_payload(instrument, date, source)
        candles = self._session_rows(rows, date, cfg)
        if len(candles) < 45:
            return {"status": "INSUFFICIENT_DATA", "instrument": instrument, "date": date, "message": f"Only {len(candles)} valid 1-minute candles found. Need at least 45.", "data_source": source, "trades": []}
        mtf = self.builder.build_from_1m(candles, ("1m", "3m", "5m", "15m", "30m"))
        day = self._day_context(candles, mtf)
        trades = self._simulate_trades(candles, mtf, day, cfg, instrument)
        summary = self._summary(trades, candles, day, cfg, source)
        option_replay = self.option_replay.replay_trades(instrument=instrument, date=date, planned_trades=trades) if trades else {"status":"NO_TRADES","trades":[],"summary":{}}
        backtest_truth_result = self.production_backtest.evaluate(instrument=instrument, date=date, option_replay=option_replay, planned_trades=trades)
        backtest_truth = backtest_truth_result.to_dict()
        mode = backtest_truth["backtest_mode"]
        warning = backtest_truth["warning"]
        mtf_quality = [r.__dict__ for r in self.builder.quality(mtf, min_candles=6)]
        timeline = self._build_replay_timeline(candles, mtf, day, trades, cfg, instrument, option_replay)
        lifecycle = self._trade_lifecycle(trades, timeline)
        data_availability = self._data_availability(source, candles, option_replay, mtf_quality, instrument, date)
        gate_summary = self._gate_summary(day, trades, timeline, data_availability, option_replay)
        decision_verdict = self._decision_verdict(day, trades, gate_summary, option_replay)
        trade_details = self._build_trade_details(trades, option_replay, cfg, instrument)
        trade_details = self._attach_loss_attribution(trade_details, day, backtest_truth)
        common_user_result = self._common_user_result(summary, day, trade_details, data_availability, decision_verdict)
        missed_trade_analysis = self._missed_trade_analysis(day, trades, timeline, candles)
        replay_summary = self._replay_summary(summary, day, timeline, lifecycle, data_availability)
        backtest_mode_proof = {
            "mode": mode,
            **backtest_truth,
        }
        payload = {
            "status": "OK",
            "instrument": instrument,
            "date": date,
            "data_source": source,
            "mode": mode,
            "backtest_mode_proof": backtest_mode_proof,
            "production_path_used": backtest_mode_proof["production_path_used"],
            "exact_option_premium_used": backtest_mode_proof["exact_option_premium_used"],
            "option_chain_snapshot_used": backtest_mode_proof["option_chain_snapshot_used"],
            "executable_bid_ask_used": backtest_mode_proof.get("executable_bid_ask_used", False),
            "expiry_optimizer_used": backtest_mode_proof.get("expiry_optimizer_used", False),
            "strike_optimizer_used": backtest_mode_proof.get("strike_optimizer_used", False),
            "late_entry_detector_used": backtest_mode_proof.get("late_entry_detector_used", False),
            "spread_value_exit_truth_used": backtest_mode_proof.get("spread_value_exit_truth_used", False),
            "missing_truth_layers": backtest_mode_proof.get("missing_truth_layers", []),
            "missing_data_impact": backtest_mode_proof["missing_data_impact"],
            "warning": warning,
            "purpose": "Date Backtest validates what OptionEdge_AI would decide for one selected trading date; Backtest Replay Pro explains the full candle-by-candle decision journey.",
            "input_contract": {
                "primary_input": "selected symbol + selected date + matching 1m Kite candle CSV",
                "expected_file": f"data/historical/{instrument}_{date}_1m_kite.csv",
                "required_columns": ["date", "open", "high", "low", "close", "volume"],
                "source_status": "FOUND" if not str(source).startswith(("NOT_FOUND", "INVALID", "KITE_RUNTIME_FETCH")) else "MISSING_OR_FETCH_FAILED",
                "exact_options_status": "AVAILABLE" if option_replay.get("status") == "OK" else "OPTIONS_EXACT_HISTORY_MISSING",
                "mode_when_options_missing": "INDEX_CANDLE_REPLAY_AVAILABLE / PROXY_OPTIONS_DECISION_MODE",
            },
            "controls_spec": self._controls_spec(),
            "data_availability": data_availability,
            "day_context": day,
            "summary": summary,
            "replay_summary": replay_summary,
            "decision_verdict": decision_verdict,
            "gate_summary": gate_summary,
            "common_user_result": common_user_result,
            "trade_details": trade_details,
            "loss_attribution_summary": self._loss_attribution_summary(trade_details, backtest_truth),
            "trades": trades,
            "entry_exit_lifecycle": lifecycle,
            "replay_timeline": timeline,
            "module_gate_timeline": self._module_gate_timeline(timeline),
            "missed_trade_analysis": missed_trade_analysis,
            "option_replay": option_replay,
            "mtf_quality": mtf_quality,
            "audit_report": self._audit_report(decision_verdict, gate_summary, missed_trade_analysis, data_availability),
        }
        self._persist(payload)
        return payload

    def _load_1m_csv(self, instrument: str, date: str) -> Tuple[List[Dict[str, Any]], str]:
        """Load the selected-symbol/selected-date 1-minute Kite CSV input.

        This is the locked dashboard input contract for Date Backtest and Backtest
        Replay Pro: selected symbol + selected date + matching 1m Kite candle CSV.
        The explicit *_1m_kite.csv filename is preferred, while legacy names are
        accepted for backward compatibility. A file for the wrong symbol/date is
        never silently accepted because that would corrupt replay conclusions.
        """
        candidates = [
            self.historical_dir / f"{instrument}_{date}_1m_kite.csv",
            self.historical_dir / f"{instrument}_{date}_1m.csv",
            self.historical_dir / f"{instrument}_{date}.csv",
            self.historical_dir / f"{instrument}_1m_kite.csv",
            self.historical_dir / f"{instrument}_1m.csv",
            self.historical_dir / f"{instrument}.csv",
        ]
        for path in candidates:
            if path.exists():
                rows = self._read_csv(path, date)
                if rows:
                    return rows, str(path)
                return [], f"INVALID_OR_EMPTY_CSV:{path}"
        if self.historical_fetcher is not None:
            fetch = self.historical_fetcher.fetch_index_1m_candles(instrument, date)
            if fetch.status == "OK" and fetch.file_path:
                return self._read_csv(Path(fetch.file_path), date), fetch.file_path
            return [], f"KITE_RUNTIME_FETCH:{fetch.status}:{fetch.error}"
        return [], "NOT_FOUND_EXPECTED:" + str(self.historical_dir / f"{instrument}_{date}_1m_kite.csv")

    def _read_csv(self, path: Path, date_filter: str) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        with path.open("r", encoding="utf-8-sig", newline="") as fh:
            reader = csv.DictReader(fh)
            headers = {str(h or "").strip().lower() for h in (reader.fieldnames or [])}
            missing = self.REQUIRED_COLUMNS - headers
            if missing or not ({"date", "timestamp", "time", "datetime"} & headers):
                return []
            for r in reader:
                ts = _dt(r.get("date") or r.get("timestamp") or r.get("time") or r.get("datetime"))
                if ts is None or ts.date().isoformat() != date_filter:
                    continue
                row = {"date": ts.isoformat(), "open": _f(r.get("open")), "high": _f(r.get("high")), "low": _f(r.get("low")), "close": _f(r.get("close")), "volume": _f(r.get("volume"))}
                if min(row["open"], row["high"], row["low"], row["close"]) > 0 and row["high"] >= row["low"]:
                    out.append(row)
        out.sort(key=lambda x: x["date"])
        return out

    def _session_rows(self, rows: List[Dict[str, Any]], date: str, cfg: ReplayConfig) -> List[Dict[str, Any]]:
        out = []
        for r in rows:
            ts = _dt(r.get("date"))
            if not ts or ts.date().isoformat() != date:
                continue
            if cfg.start_time <= ts.time() <= cfg.end_time:
                out.append(r)
        return out

    def _day_context(self, candles: List[Dict[str, Any]], mtf: Dict[str, List[Dict[str, Any]]]) -> Dict[str, Any]:
        first = candles[0]; last = candles[-1]
        high = max(_f(c["high"]) for c in candles); low = min(_f(c["low"]) for c in candles)
        change = _f(last["close"]) - _f(first["open"])
        rng = max(1.0, high - low)
        close_pos = (_f(last["close"]) - low) / rng
        thirty = mtf.get("30m", [])
        fifteen = mtf.get("15m", [])
        higher_slope = 0.0
        if len(thirty) >= 2:
            higher_slope = _f(thirty[-1]["close"]) - _f(thirty[0]["open"])
        elif len(fifteen) >= 2:
            higher_slope = _f(fifteen[-1]["close"]) - _f(fifteen[0]["open"])
        trend_score = min(100.0, abs(change) / rng * 72.0 + abs(higher_slope) / rng * 28.0)
        if change > 0 and close_pos > 0.62 and higher_slope >= 0:
            typ = "STRONG_BULLISH_TREND_DAY" if trend_score >= 55 else "MODERATE_BULLISH_DAY"
            direction = "BULLISH"
        elif change < 0 and close_pos < 0.38 and higher_slope <= 0:
            typ = "STRONG_BEARISH_TREND_DAY" if trend_score >= 55 else "MODERATE_BEARISH_DAY"
            direction = "BEARISH"
        else:
            typ = "RANGE_OR_CHOP_DAY"; direction = "SIDEWAYS"
        return {"day_type": typ, "direction": direction, "open": round(_f(first["open"]),2), "high": round(high,2), "low": round(low,2), "close": round(_f(last["close"]),2), "change_points": round(change,2), "range_points": round(rng,2), "close_position_pct": round(close_pos*100,2), "trend_score": round(trend_score,2)}

    def _simulate_trades(self, candles: List[Dict[str, Any]], mtf: Dict[str, List[Dict[str, Any]]], day: Dict[str, Any], cfg: ReplayConfig, instrument: str) -> List[Dict[str, Any]]:
        if day.get("direction") not in {"BULLISH", "BEARISH"}:
            return []
        bullish = day["direction"] == "BULLISH"
        trades: List[Dict[str, Any]] = []
        closes: List[float] = []
        vols: List[float] = []
        cum_pv = 0.0; cum_v = 0.0
        in_trade: Optional[Dict[str, Any]] = None
        last_exit_index = -99
        for i, c in enumerate(candles):
            ts = _dt(c.get("date"))
            close = _f(c["close"]); high = _f(c["high"]); low = _f(c["low"])
            vol = max(1.0, _f(c.get("volume"), 1.0)); cum_pv += close * vol; cum_v += vol
            vwap = cum_pv / max(1.0, cum_v)
            closes.append(close); vols.append(vol)
            if i < 35:
                continue
            ema9 = self._ema(closes[-30:], 9); ema21 = self._ema(closes[-45:], 21)
            momentum = close - closes[max(0, i-10)]
            pullback_ok = (low <= max(vwap, ema21) + 18 and close > ema9) if bullish else (high >= min(vwap, ema21) - 18 and close < ema9)
            structure_ok = (ema9 >= ema21 and close >= vwap and momentum > 6) if bullish else (ema9 <= ema21 and close <= vwap and momentum < -6)
            lunch = ts and time(11, 30) <= ts.time() <= time(13, 45)
            allowed_lunch = lunch and day.get("day_type", "").startswith("STRONG") and pullback_ok and structure_ok
            entry_signal = structure_ok and (pullback_ok or not lunch or allowed_lunch) and i - last_exit_index >= 8
            if in_trade:
                if bullish:
                    in_trade["best_price"] = max(in_trade["best_price"], high)
                    stop = max(in_trade["stop"], in_trade["best_price"] - cfg.trailing_points)
                    exit_reason = ""
                    if low <= stop: exit_reason = "TRAILING_STOP"
                    elif high - in_trade["entry_price"] >= cfg.target_points: exit_reason = "TARGET"
                    elif ts and ts.time() >= cfg.end_time: exit_reason = "TIME_EXIT"
                    if exit_reason:
                        exit_price = stop if exit_reason == "TRAILING_STOP" else (in_trade["entry_price"] + cfg.target_points if exit_reason == "TARGET" else close)
                        trades.append(self._close_trade(in_trade, exit_price, ts, exit_reason, cfg, bullish))
                        in_trade = None; last_exit_index = i
                else:
                    in_trade["best_price"] = min(in_trade["best_price"], low)
                    stop = min(in_trade["stop"], in_trade["best_price"] + cfg.trailing_points)
                    exit_reason = ""
                    if high >= stop: exit_reason = "TRAILING_STOP"
                    elif in_trade["entry_price"] - low >= cfg.target_points: exit_reason = "TARGET"
                    elif ts and ts.time() >= cfg.end_time: exit_reason = "TIME_EXIT"
                    if exit_reason:
                        exit_price = stop if exit_reason == "TRAILING_STOP" else (in_trade["entry_price"] - cfg.target_points if exit_reason == "TARGET" else close)
                        trades.append(self._close_trade(in_trade, exit_price, ts, exit_reason, cfg, bullish))
                        in_trade = None; last_exit_index = i
            elif entry_signal and len(trades) < cfg.max_trades:
                strategy = "bull_call_spread" if bullish else "bear_put_spread"
                alt_strategy = "bull_put_spread" if bullish else "bear_call_spread"
                in_trade = {"trade_id": f"BT-{instrument}-{ts.strftime('%Y%m%d-%H%M') if ts else i}", "instrument": instrument, "direction": day["direction"], "strategy": strategy, "alternate_defined_risk_strategy": alt_strategy, "entry_time": ts.isoformat() if ts else str(i), "entry_price": close, "stop": close - cfg.risk_points if bullish else close + cfg.risk_points, "best_price": close, "quantity": cfg.lot_size, "capital_mode": "SMALL_CAPITAL", "risk_policy": "DEFINED_RISK_ONLY_REDUCED_SIZE"}
        if in_trade:
            ts = _dt(candles[-1].get("date"))
            trades.append(self._close_trade(in_trade, _f(candles[-1]["close"]), ts, "SESSION_END", cfg, bullish))
        return trades

    def _close_trade(self, t: Dict[str, Any], exit_price: float, exit_time: Optional[datetime], reason: str, cfg: ReplayConfig, bullish: bool) -> Dict[str, Any]:
        pts = (exit_price - t["entry_price"]) if bullish else (t["entry_price"] - exit_price)
        gross = pts * cfg.lot_size * cfg.delta_proxy
        net = gross - cfg.brokerage_cost
        row = dict(t)
        row.update({"exit_time": exit_time.isoformat() if exit_time else "", "exit_price": round(exit_price, 2), "exit_reason": reason, "points_captured": round(pts, 2), "gross_pnl_proxy": round(gross, 2), "estimated_costs": cfg.brokerage_cost, "net_pnl_proxy": round(net, 2), "pnl_note": "Index-proxy estimate, not exact option premium P&L"})
        return row

    def _ema(self, values: List[float], period: int) -> float:
        if not values:
            return 0.0
        k = 2 / (period + 1)
        ema = values[0]
        for v in values[1:]:
            ema = v * k + ema * (1 - k)
        return ema

    def _summary(self, trades: List[Dict[str, Any]], candles: List[Dict[str, Any]], day: Dict[str, Any], cfg: ReplayConfig, source: str) -> Dict[str, Any]:
        pnl = [_f(t.get("net_pnl_proxy")) for t in trades]
        wins = [x for x in pnl if x > 0]; losses = [x for x in pnl if x < 0]
        return {"trades_taken": len(trades), "winning_trades": len(wins), "losing_trades": len(losses), "net_pnl_proxy": round(sum(pnl), 2), "gross_pnl_proxy": round(sum(_f(t.get("gross_pnl_proxy")) for t in trades), 2), "profit_factor_proxy": round(sum(wins)/abs(sum(losses)), 2) if losses else (999.0 if wins else 0.0), "lot_size": cfg.lot_size, "small_capital_mode": cfg.small_capital, "source_candles": len(candles), "data_source": source, "best_setup": self._best_setup_name(day), "can_show_on_dashboard": True}

    def _best_setup_name(self, day: Dict[str, Any]) -> str:
        if day.get("direction") == "BULLISH":
            return "Bull call spread or bull put spread after healthy pullback confirmation"
        if day.get("direction") == "BEARISH":
            return "Bear put spread or bear call spread after healthy pullback confirmation"
        return "No directional setup; wait or defined-risk range strategy only"



    def _strike_step(self, instrument: str) -> int:
        return 100 if str(instrument or '').upper() == 'BANKNIFTY' else 50

    def _round_strike(self, price: Any, instrument: str) -> int:
        step = self._strike_step(instrument)
        return int(round(_f(price) / step) * step)

    def _option_leg_plan(self, trade: Dict[str, Any], instrument: str) -> Dict[str, Any]:
        """Build an honest strategy leg plan for dashboard readability.

        The index CSV does not contain exact option premium/chain snapshots. This
        function therefore creates the strike/leg *plan* from the index entry
        level and marks the price mode as proxy unless RealOptionPremiumReplay
        has exact historical option candles for the same trade.
        """
        direction = str(trade.get('direction') or '').upper()
        strategy = str(trade.get('strategy') or '').lower()
        entry = _f(trade.get('entry_price'))
        step = self._strike_step(instrument)
        atm = self._round_strike(entry, instrument)
        if 'bear' in strategy or direction == 'BEARISH':
            long_type = 'PE'; short_type = 'PE'; long_strike = atm; short_strike = atm - step
            readable = 'Bear Put Spread'
        elif 'bull' in strategy or direction == 'BULLISH':
            long_type = 'CE'; short_type = 'CE'; long_strike = atm; short_strike = atm + step
            readable = 'Bull Call Spread'
        else:
            long_type = ''; short_type = ''; long_strike = atm; short_strike = atm; readable = strategy or 'AUTO'
        expiry = str(trade.get('expiry') or 'AUTO_ACTIVE_EXPIRY')
        return {
            'strategy_readable': readable,
            'expiry': expiry,
            'long_strike': long_strike,
            'short_strike': short_strike,
            'long_option_type': long_type,
            'short_option_type': short_type,
            'long_leg': f'BUY {instrument} {expiry} {long_strike} {long_type}'.strip(),
            'short_leg': f'SELL {instrument} {expiry} {short_strike} {short_type}'.strip(),
            'strike_step': step,
        }

    def _build_trade_details(self, trades: List[Dict[str, Any]], option_replay: Dict[str, Any], cfg: ReplayConfig, instrument: str) -> List[Dict[str, Any]]:
        exact_by_id = {str(t.get('trade_id')): t for t in (option_replay.get('trades') or []) if isinstance(t, dict)}
        rows: List[Dict[str, Any]] = []
        for idx, t in enumerate(trades or [], start=1):
            plan = self._option_leg_plan(t, instrument)
            exact = exact_by_id.get(str(t.get('trade_id')))
            points = _f(t.get('points_captured'))
            est_option_points = round(points * cfg.delta_proxy, 2)
            result = 'PROFIT' if _f(t.get('net_pnl_proxy')) > 0 else 'LOSS' if _f(t.get('net_pnl_proxy')) < 0 else 'FLAT'
            row = {
                'trade_no': idx,
                'trade_id': t.get('trade_id'),
                'instrument': instrument,
                'status': 'CLOSED',
                'direction': t.get('direction'),
                'strategy': t.get('strategy'),
                'strategy_readable': plan['strategy_readable'],
                'expiry': plan['expiry'],
                'long_leg': plan['long_leg'],
                'short_leg': plan['short_leg'],
                'long_strike': plan['long_strike'],
                'short_strike': plan['short_strike'],
                'entry_time': t.get('entry_time'),
                'exit_time': t.get('exit_time'),
                'entry_index_price': t.get('entry_price'),
                'exit_index_price': t.get('exit_price'),
                'index_points': t.get('points_captured'),
                'estimated_option_points': est_option_points,
                'quantity': t.get('quantity') or cfg.lot_size,
                'gross_pnl': t.get('gross_pnl_proxy'),
                'costs': t.get('estimated_costs'),
                'net_pnl': t.get('net_pnl_proxy'),
                'result': result,
                'exit_reason': t.get('exit_reason'),
                'pnl_mode': 'INDEX_PROXY',
                'price_detail': 'Index entry/exit shown. Exact option entry/exit price requires historical option premium candles.',
                'option_entry_price': '',
                'option_exit_price': '',
                'leg_pnl_details': '',
            }
            if exact:
                legs = exact.get('legs') or []
                row.update({
                    'gross_pnl': exact.get('gross_pnl'),
                    'costs': exact.get('costs'),
                    'net_pnl': exact.get('net_pnl'),
                    'result': 'PROFIT' if _f(exact.get('net_pnl')) > 0 else 'LOSS' if _f(exact.get('net_pnl')) < 0 else 'FLAT',
                    'pnl_mode': 'REAL_OPTION_PREMIUM',
                    'price_detail': 'Exact option premium replay from historical option candles.',
                    'option_entry_price': ' | '.join(f"{l.get('tradingsymbol')} {l.get('side')} entry={l.get('entry_price')}" for l in legs),
                    'option_exit_price': ' | '.join(f"{l.get('tradingsymbol')} exit={l.get('exit_price')}" for l in legs),
                    'leg_pnl_details': ' | '.join(f"{l.get('tradingsymbol')} pnl={l.get('leg_pnl')}" for l in legs),
                })
            rows.append(row)
        return rows

    def _attach_loss_attribution(self, trade_details: List[Dict[str, Any]], day: Dict[str, Any], backtest_truth: Dict[str, Any]) -> List[Dict[str, Any]]:
        out: List[Dict[str, Any]] = []
        for row in trade_details or []:
            context = {
                "backtest_mode": backtest_truth.get("backtest_mode"),
                "direction_alignment": "OK",
                "late_entry_status": row.get("late_entry_status"),
                "expiry_quality": row.get("expiry_quality"),
                "strike_quality": row.get("strike_quality"),
                "spread_width_quality": row.get("spread_width_quality"),
                "premium_risk_status": row.get("premium_risk_status"),
                "theta_risk_status": row.get("theta_risk_status"),
                "liquidity_status": row.get("liquidity_status"),
                "exit_truth_state": row.get("exit_truth_state"),
                "data_truth_status": "SAFE" if backtest_truth.get("backtest_mode") != "INDEX_PROXY_BACKTEST" else "PARTIAL",
            }
            attr = self.loss_attribution.attribute(trade=row, context=context, backtest_mode=str(backtest_truth.get("backtest_mode") or "UNKNOWN")).to_dict()
            enriched = dict(row)
            enriched.update({
                "primary_loss_reason": attr.get("primary_loss_reason"),
                "secondary_loss_reasons": attr.get("secondary_loss_reasons"),
                "loss_attribution_confidence": attr.get("confidence"),
                "loss_attribution_evidence": attr.get("evidence"),
                "loss_attribution_data_truth_warning": attr.get("data_truth_warning"),
                "loss_attribution_recommendation": attr.get("recommendation"),
                "next_fix_area": attr.get("next_fix_area"),
            })
            out.append(enriched)
        return out

    def _loss_attribution_summary(self, trade_details: List[Dict[str, Any]], backtest_truth: Dict[str, Any]) -> Dict[str, Any]:
        reasons: Dict[str, int] = {}
        for row in trade_details or []:
            key = str(row.get("primary_loss_reason") or "NO_LOSS")
            reasons[key] = reasons.get(key, 0) + 1
        return {
            "backtest_mode": backtest_truth.get("backtest_mode"),
            "data_truth_warning": backtest_truth.get("warning"),
            "primary_reason_counts": reasons,
            "exact_option_truth": bool(backtest_truth.get("backtest_mode") == "REAL_OPTION_PREMIUM_BACKTEST"),
        }

    def _common_user_result(self, summary: Dict[str, Any], day: Dict[str, Any], trade_details: List[Dict[str, Any]], data_availability: List[Dict[str, Any]], decision_verdict: Dict[str, Any]) -> List[Dict[str, Any]]:
        trades = int(summary.get('trades_taken') or 0)
        net = round(_f(summary.get('net_pnl_proxy')), 2)
        wins = int(summary.get('winning_trades') or 0)
        losses = int(summary.get('losing_trades') or 0)
        first = trade_details[0] if trade_details else {}
        mode = next((x.get('status') for x in data_availability if x.get('component') == 'Historical option premium candles'), 'UNKNOWN')
        return [{
            'final_result': 'TRADE_TAKEN' if trades else decision_verdict.get('final_verdict', 'NO_TRADE'),
            'market_direction': day.get('direction'),
            'market_move_points': day.get('change_points'),
            'trades_taken': trades,
            'winning_trades': wins,
            'losing_trades': losses,
            'net_pnl': net,
            'result': 'PROFIT' if net > 0 else 'LOSS' if net < 0 else 'NO_PNL',
            'main_trade': first.get('strategy_readable') or decision_verdict.get('selected_strategy'),
            'entry': f"{first.get('entry_time','')} @ {first.get('entry_index_price','')}" if first else 'No entry',
            'exit': f"{first.get('exit_time','')} @ {first.get('exit_index_price','')}" if first else 'No exit',
            'what_to_check_next': 'Open Trades Taken table for strike, entry, exit, points and P&L details.' if trades else decision_verdict.get('primary_reason'),
            'data_mode': mode,
        }]

    def run_replay_pro(self, instrument: str, date: str, config: Optional[ReplayConfig] = None) -> Dict[str, Any]:
        """Full intraday replay payload for Backtest Replay Pro.

        This uses the same conservative replay engine as Date Backtest but exposes
        the journey: candle checkpoints, module gates, entry/exit lifecycle,
        missed-trade diagnostics, data availability and audit-ready conclusions.
        It never fabricates unavailable historical option-chain data; when exact
        option premium replay is unavailable the payload is clearly marked as
        INDEX_PROXY_BACKTEST.
        """
        payload = self.run(instrument, date, config=config)
        payload["page_type"] = "BACKTEST_REPLAY_PRO"
        payload["replay_controls"] = {
            "play_pause": True,
            "next_candle": True,
            "previous_candle": True,
            "jump_to_entry": True,
            "jump_to_rejection": True,
            "jump_to_exit": True,
            "timeline_step": "1-minute candles; dashboard may render key checkpoints for readability",
        }
        return payload

    def _controls_spec(self) -> List[Dict[str, Any]]:
        return [
            {"control": "Symbol selector", "required": True, "values": "NIFTY / BANKNIFTY", "purpose": "Select the instrument to replay."},
            {"control": "Date selector", "required": True, "values": "Trading date", "purpose": "Run one selected trading day without mixing live state."},
            {"control": "Candle source", "required": True, "values": "Kite 1m CSV", "purpose": "Fetch/download or load data/historical/<SYMBOL>_<DATE>_1m_kite.csv as the primary replay input."},
            {"control": "Timeframe", "required": True, "values": "1m source, internally resampled to 3m/5m/15m", "purpose": "Backtest Replay Pro uses candle-by-candle 1-minute replay and MTF confirmation from the same file."},
            {"control": "Expiry selector", "required": False, "values": "Auto active expiry / manual future expiry", "purpose": "Use active non-expired option expiry when option premium data is available."},
            {"control": "Mode", "required": True, "values": "Historical replay only", "purpose": "Never places real orders; validates historical decision behaviour."},
            {"control": "Strategy selection", "required": False, "values": "Auto / bull call spread / bear put spread / defined-risk alternatives", "purpose": "Let the system choose or audit a specific strategy family."},
            {"control": "Export", "required": False, "values": "JSON / dashboard Excel", "purpose": "Create audit evidence for the selected date."},
        ]

    def _data_availability(self, source: str, candles: List[Dict[str, Any]], option_replay: Dict[str, Any], mtf_quality: List[Dict[str, Any]], instrument: str = "NIFTY", date: str = "") -> List[Dict[str, Any]]:
        option_ok = option_replay.get("status") == "OK"
        return [
            {"component": "Historical 1-minute Kite CSV", "status": "OK" if candles else "MISSING", "rows": len(candles), "source": source, "expected_file": f"data/historical/{instrument}_{date}_1m_kite.csv", "impact": "Primary required input for both Date Backtest and Backtest Replay Pro."},
            {"component": "MTF candles", "status": "OK" if all(bool(x.get("approved")) for x in mtf_quality if x.get("timeframe") in {"3m","5m","15m"}) else "CHECK", "rows": sum(int(x.get("output_count") or 0) for x in mtf_quality), "source": "built_from_1m", "impact": "Used for regime and confirmation gates."},
            {"component": "Historical option premium candles", "status": "OK" if option_ok else "PROXY_ONLY", "rows": len(option_replay.get("trades", []) or []), "source": option_replay.get("data_source") or option_replay.get("status") or "not_available", "impact": "Exact option P&L, bid/ask, premium decay and liquidity replay need this data."},
            {"component": "Historical option-chain snapshots", "status": "NOT_FABRICATED", "rows": 0, "source": "requires imported/runtime historical option data", "impact": "OI/Greeks/liquidity gate is shown honestly when unavailable."},
        ]

    def _build_replay_timeline(self, candles: List[Dict[str, Any]], mtf: Dict[str, List[Dict[str, Any]]], day: Dict[str, Any], trades: List[Dict[str, Any]], cfg: ReplayConfig, instrument: str, option_replay: Dict[str, Any]) -> List[Dict[str, Any]]:
        bullish_day = day.get("direction") == "BULLISH"
        bearish_day = day.get("direction") == "BEARISH"
        closes: List[float] = []
        cum_pv = 0.0
        cum_v = 0.0
        trade_by_entry = {str(t.get("entry_time"))[:16]: t for t in trades}
        trade_by_exit = {str(t.get("exit_time"))[:16]: t for t in trades}
        out: List[Dict[str, Any]] = []
        for i, c in enumerate(candles):
            ts = _dt(c.get("date"))
            close = _f(c.get("close")); high = _f(c.get("high")); low = _f(c.get("low")); open_ = _f(c.get("open"))
            vol = max(1.0, _f(c.get("volume"), 1.0)); cum_pv += close * vol; cum_v += vol
            vwap = cum_pv / max(1.0, cum_v)
            closes.append(close)
            ema9 = self._ema(closes[-30:], 9)
            ema21 = self._ema(closes[-45:], 21)
            momentum = close - closes[max(0, i-10)] if closes else 0.0
            intraday_direction = "BULLISH" if ema9 >= ema21 and close >= vwap and momentum > 0 else "BEARISH" if ema9 <= ema21 and close <= vwap and momentum < 0 else "NEUTRAL"
            pullback_ok = False
            structure_ok = False
            if bullish_day:
                pullback_ok = low <= max(vwap, ema21) + 18 and close > ema9
                structure_ok = ema9 >= ema21 and close >= vwap and momentum > 6
            elif bearish_day:
                pullback_ok = high >= min(vwap, ema21) - 18 and close < ema9
                structure_ok = ema9 <= ema21 and close <= vwap and momentum < -6
            mtf_status = "PASS" if (day.get("direction") == intraday_direction and day.get("direction") in {"BULLISH","BEARISH"}) else "WAIT"
            option_status = "PASS" if option_replay.get("status") == "OK" else "PROXY_ONLY"
            strategy = "bull_call_spread" if bullish_day else "bear_put_spread" if bearish_day else "NO_DIRECTIONAL_STRATEGY"
            final_decision = "WAIT"
            primary_reason = "WARMUP: need enough candles for MTF confirmation" if i < 35 else "Waiting for structure/pullback confirmation"
            if i >= 35:
                if day.get("direction") == "SIDEWAYS":
                    final_decision = "REJECT"
                    primary_reason = "RANGE_OR_CHOP_DAY: no directional edge"
                elif not structure_ok:
                    final_decision = "WAIT"
                    primary_reason = "MTF/structure not aligned yet"
                elif not pullback_ok:
                    final_decision = "WAIT"
                    primary_reason = "Waiting for better entry/pullback instead of chasing"
                elif option_status != "PASS":
                    final_decision = "TRADE_CANDIDATE_PROXY_ONLY"
                    primary_reason = "Index setup exists; exact option premium/OI/Greeks historical data unavailable"
                else:
                    final_decision = "TRADE_CANDIDATE"
                    primary_reason = "Trend, structure and pullback gates aligned"
            tkey = ts.isoformat()[:16] if ts else str(i)
            event = "CANDLE_CHECK"
            matched_trade = trade_by_entry.get(tkey) or trade_by_exit.get(tkey)
            if trade_by_entry.get(tkey):
                event = "ENTRY_TRIGGER"
                final_decision = "TRADE"
                primary_reason = "Entry trigger generated by replay engine"
            if trade_by_exit.get(tkey):
                event = "EXIT_TRIGGER"
                primary_reason = "Exit intelligence condition triggered: " + str(trade_by_exit[tkey].get("exit_reason"))
            # Keep the payload readable while preserving enough candle checkpoints for root-cause debugging.
            keep = i < 5 or i % 5 == 0 or event in {"ENTRY_TRIGGER", "EXIT_TRIGGER"} or final_decision in {"TRADE", "TRADE_CANDIDATE", "TRADE_CANDIDATE_PROXY_ONLY"}
            if not keep:
                continue
            out.append({
                "step": len(out) + 1,
                "time": ts.isoformat() if ts else str(i),
                "event": event,
                "open": round(open_, 2), "high": round(high, 2), "low": round(low, 2), "close": round(close, 2),
                "vwap": round(vwap, 2), "ema9": round(ema9, 2), "ema21": round(ema21, 2), "momentum_10m": round(momentum, 2),
                "day_direction": day.get("direction"), "intraday_direction": intraday_direction,
                "market_regime": day.get("day_type"), "gap_type": day.get("gap_type", "UNKNOWN_NO_PREV_CLOSE"),
                "mtf_status": mtf_status, "structure_gate": "PASS" if structure_ok else "WAIT", "entry_timing_gate": "PASS" if pullback_ok else "WAIT",
                "option_premium_gate": option_status, "oi_greeks_liquidity_gate": "PASS" if option_replay.get("status") == "OK" else "DATA_REQUIRED",
                "risk_gate": "PASS" if final_decision not in {"REJECT"} else "BLOCK",
                "active_strategy": strategy,
                "decision": final_decision,
                "primary_reason": primary_reason,
                "trade_id": matched_trade.get("trade_id") if isinstance(matched_trade, dict) else "",
                "exit_reason": matched_trade.get("exit_reason") if isinstance(matched_trade, dict) else "",
            })
        return out

    def _module_gate_timeline(self, timeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows = []
        for r in timeline:
            rows.append({
                "time": r.get("time"),
                "data_truth": "PASS",
                "market_regime": r.get("market_regime"),
                "mtf": r.get("mtf_status"),
                "strategy_suitability": "PASS" if r.get("active_strategy") not in {"NO_DIRECTIONAL_STRATEGY", ""} else "WAIT",
                "entry_timing": r.get("entry_timing_gate"),
                "oi_greeks_liquidity": r.get("oi_greeks_liquidity_gate"),
                "risk": r.get("risk_gate"),
                "final_decision": r.get("decision"),
                "reason": r.get("primary_reason"),
            })
        return rows

    def _trade_lifecycle(self, trades: List[Dict[str, Any]], timeline: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for t in trades:
            rows.append({"time": t.get("entry_time"), "trade_id": t.get("trade_id"), "stage": "ENTRY", "strategy": t.get("strategy"), "index_price": t.get("entry_price"), "action": "OPEN_SIMULATED_POSITION", "reason": "Replay entry conditions aligned"})
            rows.append({"time": t.get("exit_time"), "trade_id": t.get("trade_id"), "stage": "EXIT", "strategy": t.get("strategy"), "index_price": t.get("exit_price"), "action": "CLOSE_SIMULATED_POSITION", "reason": t.get("exit_reason"), "points_captured": t.get("points_captured"), "net_pnl_proxy": t.get("net_pnl_proxy")})
        if not rows:
            first_reject = next((x for x in timeline if x.get("decision") in {"REJECT", "WAIT", "TRADE_CANDIDATE_PROXY_ONLY"}), {})
            rows.append({"time": first_reject.get("time", ""), "trade_id": "NO_TRADE", "stage": "NO_ENTRY", "strategy": first_reject.get("active_strategy", ""), "action": "NO_SIMULATED_TRADE", "reason": first_reject.get("primary_reason", "No qualifying replay entry." )})
        return rows

    def _gate_summary(self, day: Dict[str, Any], trades: List[Dict[str, Any]], timeline: List[Dict[str, Any]], data_availability: List[Dict[str, Any]], option_replay: Dict[str, Any]) -> List[Dict[str, Any]]:
        latest = timeline[-1] if timeline else {}
        option_ok = option_replay.get("status") == "OK"
        return [
            {"gate": "Historical data load", "status": "PASS" if timeline else "FAIL", "meaning": "Selected date has intraday candles", "detail": next((x.get("status") for x in data_availability if x.get("component") in {"Historical 1-minute Kite CSV", "Historical 1-minute candles"}), "UNKNOWN")},
            {"gate": "Market regime", "status": "PASS" if day.get("direction") in {"BULLISH","BEARISH"} else "WAIT", "meaning": "Trend day detection", "detail": f"{day.get('day_type')} / {day.get('direction')}"},
            {"gate": "MTF confirmation", "status": latest.get("mtf_status", "WAIT"), "meaning": "Multi-timeframe alignment", "detail": latest.get("primary_reason", "")},
            {"gate": "Strategy suitability", "status": "PASS" if day.get("direction") in {"BULLISH","BEARISH"} else "WAIT", "meaning": "Bull/bear defined-risk strategy selection", "detail": self._best_setup_name(day)},
            {"gate": "Option premium/OI/Greeks/liquidity", "status": "PASS" if option_ok else "DATA_REQUIRED", "meaning": "Exact options validation", "detail": "Exact option replay available" if option_ok else "Historical option premium/chain not available; report remains proxy-only, not fabricated."},
            {"gate": "Entry/Exit lifecycle", "status": "PASS" if trades else "NO_TRADE", "meaning": "Whether replay generated an entry and exit", "detail": f"{len(trades)} simulated trade(s)"},
            {"gate": "Final verdict", "status": "TRADE" if trades else "WAIT_OR_NO_TRADE", "meaning": "Date-level outcome", "detail": "Trade simulated" if trades else "No full entry lifecycle generated"},
        ]

    def _decision_verdict(self, day: Dict[str, Any], trades: List[Dict[str, Any]], gate_summary: List[Dict[str, Any]], option_replay: Dict[str, Any]) -> Dict[str, Any]:
        option_ok = option_replay.get("status") == "OK"
        if trades and option_ok:
            verdict = "TRADE"
        elif trades:
            verdict = "TRADE_PROXY_ONLY"
        elif day.get("direction") in {"BULLISH", "BEARISH"}:
            verdict = "WAIT_OR_REJECT"
        else:
            verdict = "NO_TRADE"
        return {
            "final_verdict": verdict,
            "selected_strategy": self._best_setup_name(day),
            "trade_count": len(trades),
            "day_direction": day.get("direction"),
            "market_regime": day.get("day_type"),
            "requires_option_data_for_final_pnl": not option_ok,
            "primary_reason": gate_summary[-1].get("detail") if gate_summary else "No gates available",
        }

    def _missed_trade_analysis(self, day: Dict[str, Any], trades: List[Dict[str, Any]], timeline: List[Dict[str, Any]], candles: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        candidates = [x for x in timeline if str(x.get("decision", "")).startswith("TRADE_CANDIDATE")]
        rows: List[Dict[str, Any]] = []
        if trades:
            rows.append({"verdict": "TRADE_TAKEN_IN_REPLAY", "detail": f"{len(trades)} trade(s) generated.", "debug_value": "Use lifecycle table for entry/exit audit."})
        elif candidates:
            first = candidates[0]
            rows.append({"verdict": "MISSED_OR_BLOCKED_CANDIDATE", "time": first.get("time"), "detail": first.get("primary_reason"), "debug_value": "Option premium/OI/Greeks historical data may be required before approving."})
        elif day.get("direction") in {"BULLISH", "BEARISH"}:
            rows.append({"verdict": "TREND_SEEN_BUT_NO_ENTRY", "detail": "Replay classified a directional day but did not find a pullback/structure entry meeting rules.", "debug_value": "Review timeline structure_gate and entry_timing_gate."})
        else:
            rows.append({"verdict": "NO_DIRECTIONAL_EDGE", "detail": "Replay classified day as sideways/chop.", "debug_value": "No missed directional trade inferred."})
        if candles:
            rows[0]["full_day_move_points"] = round(_f(candles[-1].get("close")) - _f(candles[0].get("open")), 2)
            rows[0]["session_range_points"] = round(max(_f(c.get("high")) for c in candles) - min(_f(c.get("low")) for c in candles), 2)
        return rows

    def _replay_summary(self, summary: Dict[str, Any], day: Dict[str, Any], timeline: List[Dict[str, Any]], lifecycle: List[Dict[str, Any]], data_availability: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [
            {"metric": "Final verdict", "value": "TRADE" if summary.get("trades_taken") else "NO_TRADE_OR_WAIT", "meaning": "Selected date replay outcome"},
            {"metric": "Market regime", "value": day.get("day_type"), "meaning": day.get("direction")},
            {"metric": "Timeline checkpoints", "value": len(timeline), "meaning": "Candle/event checkpoints available for debugging"},
            {"metric": "Trades", "value": summary.get("trades_taken"), "meaning": "Simulated entries generated"},
            {"metric": "Net P&L", "value": summary.get("net_pnl_proxy"), "meaning": "Proxy or exact depending on data mode"},
            {"metric": "Data mode", "value": next((x.get("status") for x in data_availability if x.get("component") == "Historical option premium candles"), "UNKNOWN"), "meaning": "Exact option replay readiness"},
        ]

    def _audit_report(self, decision_verdict: Dict[str, Any], gate_summary: List[Dict[str, Any]], missed_trade_analysis: List[Dict[str, Any]], data_availability: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        return [
            {"section": "Verdict", "finding": decision_verdict.get("final_verdict"), "evidence": decision_verdict.get("primary_reason")},
            {"section": "Data", "finding": "; ".join(f"{x.get('component')}={x.get('status')}" for x in data_availability), "evidence": "No unavailable option-chain data is fabricated."},
            {"section": "Gates", "finding": "; ".join(f"{x.get('gate')}={x.get('status')}" for x in gate_summary), "evidence": "Module-wise gate summary generated."},
            {"section": "Missed trade", "finding": missed_trade_analysis[0].get("verdict") if missed_trade_analysis else "UNKNOWN", "evidence": missed_trade_analysis[0].get("detail") if missed_trade_analysis else ""},
        ]

    def _persist(self, payload: Dict[str, Any]) -> None:
        try:
            self.output_dir.mkdir(parents=True, exist_ok=True)
            import json
            name = f"datewise_backtest_{payload.get('instrument')}_{payload.get('date')}.json"
            (self.output_dir / name).write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
        except Exception:
            pass

    def _no_data_payload(self, instrument: str, date: str, source: str = "NOT_FOUND") -> Dict[str, Any]:
        msg = "Selected-date 1-minute candles are not available in the local historical dataset."
        if str(source).startswith("KITE_RUNTIME_FETCH"):
            msg += " Runtime historical fetch was attempted by a non-dashboard workflow but did not provide usable data."
        else:
            msg += " Dashboard backtest/replay APIs do not fetch broker history; collect/refresh data through the approved runtime or CLI workflow first."
        return {
            "status": "NO_INTRADAY_DATA",
            "instrument": instrument,
            "date": date,
            "message": msg,
            "data_source": source,
            "expected_runtime_source": "LOCAL_PRECOLLECTED_1M_CSV_OR_APPROVED_CMV_DATASET",
            "input_contract": {"primary_input": "selected symbol + selected date + matching 1m Kite candle CSV", "expected_file": f"data/historical/{instrument}_{date}_1m_kite.csv", "required_columns": ["date", "open", "high", "low", "close", "volume"]},
            "manual_csv_required": False,
            "mode": "NOT_RUN",
            "controls_spec": self._controls_spec(),
            "data_availability": [{"component": "Historical 1-minute Kite CSV", "status": "MISSING", "rows": 0, "source": source, "impact": "Backtest cannot run without selected-date intraday candles."}],
            "summary": {"trades_taken": 0, "net_pnl_proxy": 0.0},
            "replay_summary": [],
            "decision_verdict": {"final_verdict": "NO_DATA", "primary_reason": msg},
            "gate_summary": [{"gate": "Historical data load", "status": "FAIL", "meaning": "Cannot run selected-date backtest", "detail": msg}],
            "common_user_result": [{"final_result": "NO_DATA", "trades_taken": 0, "net_pnl": 0, "what_to_check_next": msg}],
            "trade_details": [],
            "trades": [],
            "entry_exit_lifecycle": [],
            "replay_timeline": [],
            "module_gate_timeline": [],
            "missed_trade_analysis": [],
            "audit_report": [],
            "dashboard_supported": True,
        }
