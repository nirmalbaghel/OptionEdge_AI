from __future__ import annotations

import json
import math
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Tuple


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null", "—"):
            return default
        return float(value)
    except Exception:
        return default


def _first(*values: Any, default: Any = "") -> Any:
    for value in values:
        if value not in (None, "", "None", "null", "—"):
            return value
    return default


def _load_json(value: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    if not isinstance(value, str) or not value.strip():
        return value
    try:
        return json.loads(value)
    except Exception:
        return value


def _inst(row: Dict[str, Any]) -> str:
    text = " ".join(str(row.get(k, "")) for k in (
        "instrument", "symbol", "underlying", "underlying_symbol", "index", "name", "tradingsymbol", "message", "reason"
    ))
    up = text.upper()
    if "BANKNIFTY" in up:
        return "BANKNIFTY"
    if "NIFTY" in up:
        return "NIFTY"
    return str(_first(row.get("instrument"), row.get("symbol"), row.get("underlying"), row.get("underlying_symbol"), default="")).upper()


def _ts(row: Dict[str, Any]) -> str:
    return str(_first(row.get("timestamp"), row.get("last_update_time"), row.get("logged_at"), row.get("created_at"), row.get("entry_time"), row.get("time"), default=""))


def _expiry(row: Dict[str, Any]) -> str:
    return str(_first(row.get("expiry"), row.get("expiry_date"), row.get("expiration"), row.get("contract_expiry"), default=""))[:10]


def _option_type(row: Dict[str, Any]) -> str:
    typ = str(_first(row.get("option_type"), row.get("right"), row.get("type"), row.get("cp"), default="")).upper()
    if typ in {"CALL", "C"}:
        typ = "CE"
    if typ in {"PUT", "P"}:
        typ = "PE"
    tsym = str(row.get("tradingsymbol") or row.get("trading_symbol") or row.get("symbol") or "").upper()
    if typ not in {"CE", "PE"}:
        if tsym.endswith("CE") or re.search(r"\dCE$", tsym):
            typ = "CE"
        elif tsym.endswith("PE") or re.search(r"\dPE$", tsym):
            typ = "PE"
    return typ


def _strike(row: Dict[str, Any]) -> float:
    for k in ("strike", "strike_price", "strikePrice", "k"):
        v = _f(row.get(k), 0.0)
        if v:
            return v
    tsym = str(row.get("tradingsymbol") or row.get("trading_symbol") or "")
    nums = re.findall(r"(\d{4,6})(?:CE|PE)$", tsym.upper())
    return float(nums[-1]) if nums else 0.0


def _norm_iv(v: Any) -> float:
    x = _f(v, 0.0)
    if 0 < x < 1:
        return round(x * 100.0, 4)
    return x


def _safe_round(value: float, digits: int = 2) -> Any:
    return round(value, digits) if value else ""


@dataclass
class OptionPoint:
    instrument: str = ""
    timestamp: str = ""
    expiry: str = ""
    strike: float = 0.0
    option_type: str = ""
    transaction: str = ""
    tradingsymbol: str = ""
    instrument_token: Any = ""
    ltp: float = 0.0
    oi: float = 0.0
    oi_change_pct: float = 0.0
    volume: float = 0.0
    bid: float = 0.0
    ask: float = 0.0
    iv: float = 0.0
    delta: float = 0.0
    gamma: float = 0.0
    theta: float = 0.0
    vega: float = 0.0
    source: str = ""
    quality: str = "LIVE_PARTIAL"
    unified_data_status: str = ""
    unified_data_gate_reason: str = ""


class OptionChainIntelligenceBuilder:
    """Build symbol-scoped option-chain intelligence from real captured data.

    No synthetic/fake strikes are ever inserted. If the live pipeline has only
    a partial ladder, this builder returns the partial ladder with clear data
    quality status. The UI and Excel exports can then show honest warnings.
    """

    MIN_FULL_ROWS = 9

    def build(
        self,
        *,
        instrument: Optional[str],
        data: Dict[str, List[Dict[str, Any]]],
        decisions: List[Dict[str, Any]],
        candidates: List[Dict[str, Any]],
        predictions: List[Dict[str, Any]],
        volatility_rows: List[Dict[str, Any]],
        data_truth_legs: List[Dict[str, Any]],
        strike_rows: List[Dict[str, Any]],
        trade_legs: List[Dict[str, Any]],
    ) -> Dict[str, Any]:
        symbol = (instrument or "ALL").upper()
        live_option_rows = self._option_rows_from_data(data)
        # v11.28.48: Dashboard, Excel and decisioning must all read the same
        # unified live option-chain data-truth stream. Do not silently build the
        # professional option-chain page from trade_legs/strike_selection fallbacks;
        # those are execution artifacts, not a broker-backed full ladder.
        points = self._collect_points(symbol, live_option_rows, [], [], [])
        latest_decision = self._latest(decisions)
        latest_candidate = self._latest(candidates)
        latest_prediction = self._latest(predictions)
        latest_vol = self._latest(volatility_rows)
        spot = self._spot(latest_prediction, latest_decision, latest_candidate, points)
        rows = self._chain_rows(points, spot)
        rows = self._prefer_atm_window(rows, spot, self.MIN_FULL_ROWS)
        atm = self._atm_strike(rows, spot)
        pcr = self._pcr(rows)
        max_pain = self._max_pain(rows)
        atm_iv = self._atm_iv(rows, atm, latest_vol)
        ivp = _f(_first(latest_vol.get("iv_percentile"), latest_vol.get("iv_rank"), latest_vol.get("ivp"), default=0.0), 0.0)
        theta_risk = self._theta_risk(rows, atm)
        gamma_risk = self._gamma_risk(rows, atm)
        data_status, data_notes = self._data_status(rows, points)
        mood = self._mood(symbol, pcr, ivp, theta_risk, rows, latest_prediction, latest_decision, data_status)
        strike_insights = self._strike_insights(rows, atm, max_pain, mood)
        records = self._decision_watchlist(symbol, mood, pcr, ivp, theta_risk, gamma_risk, latest_decision, latest_candidate, data_status)
        latest_ts = _first(latest_prediction.get("timestamp"), latest_decision.get("timestamp"), _ts(self._latest([p.__dict__ for p in points])), default=datetime.now().isoformat(timespec="seconds"))
        summary = {
            "instrument": symbol,
            "timestamp": latest_ts,
            "data_status": data_status,
            "data_source": self._source_label(points),
            "data_quality_notes": data_notes,
            "observed_strike_rows": len(rows),
            "spot": round(spot, 2) if spot else "",
            "atm_strike": atm or "",
            "pcr": pcr if pcr != "" else "",
            "max_pain": max_pain or "",
            "atm_iv": atm_iv if atm_iv != "" else "",
            "iv_percentile": ivp if ivp else "",
            "theta_decay_risk": theta_risk,
            "gamma_risk": gamma_risk,
            "market_mood": mood["market_mood"],
            "direction_bias": mood["direction_bias"],
            "support_zone": mood["support_zone"],
            "resistance_zone": mood["resistance_zone"],
            "premium_risk": mood["premium_risk"],
            "expiry_risk": mood["expiry_risk"],
            "suggested_strategy": mood["suggested_strategy"],
            "action": mood["action"],
            "confidence_score": mood["confidence_score"],
            "simple_explanation": mood["simple_explanation"],
            "decision_use": "OBSERVE_ONLY_PENDING_VALIDATION",
            "paper_live_scope": "Same dashboard intelligence is visible in PAPER and LIVE. It does not bypass final risk/execution gates.",
        }
        return {
            "summary": [summary],
            "chain": rows,
            "greeks": rows,
            "market_mood": [mood],
            "strike_insights": strike_insights,
            "decision_watchlist": records,
            "data_quality": [{"instrument": symbol, "timestamp": latest_ts, "data_status": data_status, "observed_strike_rows": len(rows), "source": summary["data_source"], "reason": data_notes}],
        }

    def _option_rows_from_data(self, data: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for cat in (
            "option_chain", "option_chain_snapshot", "option_chain_snapshots", "option_chain_ticks",
            "option_quotes", "live_option_chain", "kite_option_chain", "broker_option_chain",
            "kite_quotes", "option_quote_snapshot",
        ):
            rows.extend(data.get(cat, []))
        # Some quote snapshots keep nested arrays under `rows`/`chain`/`option_chain`.
        expanded: List[Dict[str, Any]] = []
        for row in rows:
            nested = None
            for k in ("rows", "chain", "option_chain", "options", "data"):
                value = _load_json(row.get(k)) if isinstance(row, dict) else None
                if isinstance(value, list):
                    nested = value
                    break
            if nested:
                for item in nested:
                    if isinstance(item, dict):
                        merged = dict(row)
                        merged.update(item)
                        expanded.append(merged)
            elif isinstance(row, dict):
                expanded.append(row)
        return expanded

    def _collect_points(self, symbol: str, live_rows: List[Dict[str, Any]], data_truth_legs: List[Dict[str, Any]], strike_rows: List[Dict[str, Any]], trade_legs: List[Dict[str, Any]]) -> List[OptionPoint]:
        pts: List[OptionPoint] = []
        for row in live_rows:
            self._append_row_points(pts, row, symbol, "unified_live_option_chain")
        for row in data_truth_legs:
            self._append_row_points(pts, row, symbol, "data_truth_legs")
        for row in trade_legs:
            self._append_row_points(pts, row, symbol, "trade_legs")
        for row in strike_rows:
            raw = _load_json(row.get("legs")) or _load_json(row.get("strike_selection_json")) or _load_json(row.get("raw_json"))
            if isinstance(raw, dict):
                raw = raw.get("legs") or raw.get("selected_legs") or raw.get("option_legs") or []
            if isinstance(raw, list):
                for leg in raw:
                    if isinstance(leg, dict):
                        merged = dict(leg)
                        merged.setdefault("timestamp", _ts(row))
                        merged.setdefault("logged_at", row.get("logged_at"))
                        merged.setdefault("expiry", row.get("expiry"))
                        self._append_row_points(pts, merged, symbol, "strike_selection")
        by_key: Dict[Tuple[str, str, float, str], OptionPoint] = {}
        for p in pts:
            if not p.strike or p.option_type not in {"CE", "PE"}:
                continue
            if symbol != "ALL" and p.instrument and p.instrument != symbol:
                continue
            key = (p.instrument or symbol, p.expiry, p.strike, p.option_type)
            if key not in by_key or (p.timestamp, p.source) >= (by_key[key].timestamp, by_key[key].source):
                by_key[key] = p
        return sorted(by_key.values(), key=lambda x: (x.expiry or "", x.strike, x.option_type))

    def _append_row_points(self, pts: List[OptionPoint], row: Dict[str, Any], symbol: str, source: str) -> None:
        if not isinstance(row, dict):
            return
        # Combined-row format containing separate CE/PE fields.
        has_combined = any(k in row for k in ("call_ltp", "ce_ltp", "call_oi", "ce_oi", "put_ltp", "pe_ltp", "put_oi", "pe_oi"))
        if has_combined:
            base = {k: v for k, v in row.items() if not k.lower().startswith(("call_", "put_", "ce_", "pe_"))}
            for typ, prefixes in (("CE", ("call_", "ce_")), ("PE", ("put_", "pe_"))):
                leg = dict(base)
                leg["option_type"] = typ
                for k, v in row.items():
                    lk = k.lower()
                    for pre in prefixes:
                        if lk.startswith(pre):
                            leg[lk[len(pre):]] = v
                            break
                if _f(_first(leg.get("ltp"), leg.get("last_price"), leg.get("oi"), default=0.0), 0.0) or _strike(leg):
                    self._append_row_points(pts, leg, symbol, source)
            return
        inst = _inst(row) or symbol
        if symbol != "ALL" and inst and inst != symbol:
            return
        typ = _option_type(row)
        strike = _strike(row)
        if typ not in {"CE", "PE"} or not strike:
            return
        pts.append(self._point_from_flat(row, source=source, instrument=inst, typ=typ, strike=strike))

    def _point_from_flat(self, row: Dict[str, Any], source: str, instrument: str, typ: str, strike: float) -> OptionPoint:
        tsym = str(_first(row.get("tradingsymbol"), row.get("trading_symbol"), row.get("symbol"), default="")).upper()
        ltp = _f(_first(row.get("ltp"), row.get("last_price"), row.get("current_price"), row.get("price"), row.get("entry_price"), row.get("close"), default=0.0), 0.0)
        oi = _f(_first(row.get("oi"), row.get("open_interest"), row.get("oi_lots"), row.get("openInterest"), default=0.0), 0.0)
        return OptionPoint(
            instrument=instrument,
            timestamp=_ts(row),
            expiry=_expiry(row),
            strike=strike,
            option_type=typ,
            transaction=str(_first(row.get("transaction"), row.get("side"), row.get("transaction_type"), default="")),
            tradingsymbol=tsym,
            instrument_token=_first(row.get("instrument_token"), row.get("token"), default=""),
            ltp=ltp,
            oi=oi,
            oi_change_pct=_f(_first(row.get("oi_change_pct"), row.get("oi_change"), row.get("oi_chg_pct"), row.get("change_in_oi_pct"), row.get("oi_day_change_pct"), default=0.0), 0.0),
            volume=_f(_first(row.get("volume"), row.get("volume_traded"), row.get("last_quantity"), default=0.0), 0.0),
            bid=_f(_first(row.get("bid"), row.get("best_bid"), row.get("buy_price"), default=0.0), 0.0),
            ask=_f(_first(row.get("ask"), row.get("best_ask"), row.get("sell_price"), default=0.0), 0.0),
            iv=_norm_iv(_first(row.get("iv"), row.get("implied_volatility"), row.get("impliedVolatility"), default=0.0)),
            delta=_f(row.get("delta"), 0.0),
            gamma=_f(row.get("gamma"), 0.0),
            theta=_f(row.get("theta"), 0.0),
            vega=_f(row.get("vega"), 0.0),
            source=source,
            quality="LIVE_FULL" if source in {"kite_live_option_chain", "unified_live_option_chain"} and ltp and (oi or row.get("oi") in (0, "0")) else "LIVE_PARTIAL",
            unified_data_status=str(_first(row.get("unified_data_status"), row.get("data_status"), default="")),
            unified_data_gate_reason=str(_first(row.get("unified_data_gate_reason"), row.get("gate_reason"), default="")),
        )

    def _chain_rows(self, points: List[OptionPoint], spot: float) -> List[Dict[str, Any]]:
        by_strike: Dict[float, Dict[str, Any]] = defaultdict(dict)
        for p in points:
            side = "call" if p.option_type == "CE" else "put"
            row = by_strike[p.strike]
            row.setdefault("instrument", p.instrument)
            row.setdefault("expiry", p.expiry)
            row["strike"] = p.strike
            row[f"{side}_tradingsymbol"] = p.tradingsymbol
            row[f"{side}_instrument_token"] = p.instrument_token
            row[f"{side}_ltp"] = _safe_round(p.ltp, 2)
            row[f"{side}_oi"] = _safe_round(p.oi, 2)
            row[f"{side}_oi_change_pct"] = _safe_round(p.oi_change_pct, 2)
            row[f"{side}_volume"] = _safe_round(p.volume, 2)
            row[f"{side}_bid"] = _safe_round(p.bid, 2)
            row[f"{side}_ask"] = _safe_round(p.ask, 2)
            row[f"{side}_iv"] = _safe_round(p.iv, 4)
            row[f"{side}_delta"] = _safe_round(p.delta, 4)
            row[f"{side}_gamma"] = _safe_round(p.gamma, 6)
            row[f"{side}_theta"] = _safe_round(p.theta, 4)
            row[f"{side}_vega"] = _safe_round(p.vega, 4)
            row[f"{side}_source"] = p.source
            row[f"{side}_quality"] = p.quality
            if p.unified_data_status:
                row["unified_data_status"] = p.unified_data_status
            if p.unified_data_gate_reason:
                row["unified_data_gate_reason"] = p.unified_data_gate_reason
            row["timestamp"] = max(str(row.get("timestamp", "")), p.timestamp)
        rows = []
        atm = self._atm_strike(list(by_strike.values()), spot)
        for strike in sorted(by_strike):
            r = by_strike[strike]
            r["strike"] = int(strike) if float(strike).is_integer() else strike
            r["moneyness"] = "ATM" if atm and float(strike) == float(atm) else ("OTM/ITM" if spot else "OBSERVED")
            r["data_quality"] = self._row_quality(r)
            rows.append(r)
        max_call = max([_f(r.get("call_oi"), 0.0) for r in rows] or [0.0])
        max_put = max([_f(r.get("put_oi"), 0.0) for r in rows] or [0.0])
        for r in rows:
            r["call_pressure_pct"] = round((_f(r.get("call_oi"), 0.0) / max_call) * 100, 2) if max_call else ""
            r["put_pressure_pct"] = round((_f(r.get("put_oi"), 0.0) / max_put) * 100, 2) if max_put else ""
        return rows

    def _prefer_atm_window(self, rows: List[Dict[str, Any]], spot: float, target_rows: int) -> List[Dict[str, Any]]:
        if len(rows) <= target_rows or not spot:
            return rows
        return sorted(sorted(rows, key=lambda r: abs(_f(r.get("strike"), 0) - spot))[:target_rows], key=lambda r: _f(r.get("strike"), 0))

    def _row_quality(self, row: Dict[str, Any]) -> str:
        has_ltp = row.get("call_ltp") not in (None, "") or row.get("put_ltp") not in (None, "")
        has_oi = row.get("call_oi") not in (None, "") or row.get("put_oi") not in (None, "")
        has_greeks = any(row.get(k) not in (None, "") for k in ("call_delta", "put_delta", "call_theta", "put_theta", "call_iv", "put_iv"))
        if has_ltp and has_oi and has_greeks:
            return "LIVE_FULL"
        if has_ltp or has_oi or has_greeks:
            return "LIVE_PARTIAL"
        return "NO_CHAIN_DATA"

    def _spot(self, pred: Dict[str, Any], dec: Dict[str, Any], cand: Dict[str, Any], points: List[OptionPoint]) -> float:
        for row in (pred, dec, cand):
            for k in ("spot", "underlying_price", "underlying", "last_price", "close", "index_price", "ltp"):
                v = _f(row.get(k), 0.0)
                if v:
                    return v
        strikes = [p.strike for p in points if p.strike]
        return sorted(strikes)[len(strikes)//2] if strikes else 0.0

    def _atm_strike(self, rows: List[Dict[str, Any]], spot: float) -> Any:
        strikes = [_f(r.get("strike"), 0.0) for r in rows if _f(r.get("strike"), 0.0)]
        if not strikes:
            return ""
        base = spot or sorted(strikes)[len(strikes)//2]
        atm = min(strikes, key=lambda s: abs(s - base))
        return int(atm) if float(atm).is_integer() else atm

    def _latest(self, rows: List[Dict[str, Any]]) -> Dict[str, Any]:
        if not rows:
            return {}
        return sorted(rows, key=_ts)[-1]

    def _pcr(self, rows: List[Dict[str, Any]]) -> Any:
        pe = sum(_f(r.get("put_oi"), 0.0) for r in rows)
        ce = sum(_f(r.get("call_oi"), 0.0) for r in rows)
        return round(pe / ce, 3) if ce else ""

    def _max_pain(self, rows: List[Dict[str, Any]]) -> Any:
        if not rows or not any(_f(r.get("call_oi"), 0) + _f(r.get("put_oi"), 0) for r in rows):
            return ""
        strikes = [_f(r.get("strike"), 0.0) for r in rows if _f(r.get("strike"), 0)]
        best = None
        best_loss = None
        for s in strikes:
            loss = 0.0
            for r in rows:
                k = _f(r.get("strike"), 0)
                loss += max(0, s - k) * _f(r.get("call_oi"), 0)
                loss += max(0, k - s) * _f(r.get("put_oi"), 0)
            if best_loss is None or loss < best_loss:
                best_loss = loss
                best = s
        return int(best) if best is not None and float(best).is_integer() else best

    def _atm_iv(self, rows: List[Dict[str, Any]], atm: Any, vol: Dict[str, Any]) -> Any:
        if vol:
            v = _norm_iv(_first(vol.get("atm_iv"), vol.get("iv"), default=0.0))
            if v:
                return round(v, 4)
        for r in rows:
            if str(r.get("strike")) == str(atm):
                vals = [_f(r.get("call_iv"), 0), _f(r.get("put_iv"), 0)]
                vals = [v for v in vals if v]
                return round(sum(vals) / len(vals), 4) if vals else ""
        return ""

    def _theta_risk(self, rows: List[Dict[str, Any]], atm: Any) -> str:
        vals = []
        for r in rows:
            if str(r.get("strike")) == str(atm):
                vals.extend([abs(_f(r.get("call_theta"), 0)), abs(_f(r.get("put_theta"), 0))])
        m = max(vals) if vals else 0.0
        return "High" if m >= 1.0 else "Moderate" if m > 0 else "Waiting for Greeks"

    def _gamma_risk(self, rows: List[Dict[str, Any]], atm: Any) -> str:
        vals = []
        for r in rows:
            if str(r.get("strike")) == str(atm):
                vals.extend([abs(_f(r.get("call_gamma"), 0)), abs(_f(r.get("put_gamma"), 0))])
        m = max(vals) if vals else 0.0
        return "Elevated" if m >= 0.001 else "Normal" if m > 0 else "Waiting for Greeks"

    def _data_status(self, rows: List[Dict[str, Any]], points: List[OptionPoint]) -> Tuple[str, str]:
        if not rows:
            return "NO_CHAIN_DATA", "No unified live option-chain data-truth rows were captured for this symbol/filter. No dummy rows inserted."
        unified_statuses = [str(r.get("unified_data_status", "")).upper() for r in rows if r.get("unified_data_status")]
        unified_reasons = [str(r.get("unified_data_gate_reason", "")) for r in rows if r.get("unified_data_gate_reason")]
        statuses = [self._row_quality(r) for r in rows]
        has_oi = any(_f(r.get("call_oi"), 0) or _f(r.get("put_oi"), 0) for r in rows)
        has_greeks = any(r.get(k) not in (None, "") for r in rows for k in ("call_delta", "put_delta", "call_theta", "put_theta", "call_iv", "put_iv"))
        if unified_statuses and all(s == "LIVE_FULL" for s in unified_statuses) and has_oi and has_greeks:
            return "LIVE_FULL", f"{len(rows)} unified live strike rows available from {self._source_label(points)}."
        if unified_statuses and any(s == "LIVE_PARTIAL" for s in unified_statuses):
            reason = "; ".join(dict.fromkeys([r for r in unified_reasons if r]))
            return "LIVE_PARTIAL", (reason or "Unified live option-chain gate is partial") + ". No fake/dummy rows inserted."
        missing = []
        if len(rows) < self.MIN_FULL_ROWS:
            missing.append(f"only {len(rows)} strike row(s) available; expected at least {self.MIN_FULL_ROWS} for a full ladder")
        if not has_oi:
            missing.append("OI missing")
        if not has_greeks:
            missing.append("Greeks/IV incomplete")
        if not missing:
            return "LIVE_FULL", f"{len(rows)} unified/live option-chain strike rows available from {self._source_label(points)}."
        return "LIVE_PARTIAL", "; ".join(missing) + ". No fake/dummy rows inserted."

    def _source_label(self, points: List[OptionPoint]) -> str:
        if not points:
            return "NONE"
        counts = defaultdict(int)
        for p in points:
            counts[p.source] += 1
        return ", ".join(f"{k}:{v}" for k, v in sorted(counts.items()))

    def _mood(self, symbol: str, pcr: Any, ivp: float, theta_risk: str, rows: List[Dict[str, Any]], pred: Dict[str, Any], dec: Dict[str, Any], data_status: str) -> Dict[str, Any]:
        total_call = sum(_f(r.get("call_oi"), 0) for r in rows)
        total_put = sum(_f(r.get("put_oi"), 0) for r in rows)
        bias = str(_first(pred.get("market_move_bias"), pred.get("next_candle_bias"), dec.get("chart_direction"), default="UNKNOWN")).upper()
        premium_risk = "High" if ivp >= 80 or theta_risk == "High" else "Moderate" if ivp or theta_risk != "Waiting for Greeks" else "Waiting for IV/Theta"
        expiry_risk = "High" if theta_risk == "High" else "Moderate" if theta_risk == "Moderate" else "Waiting for expiry/Greeks"
        if data_status == "NO_CHAIN_DATA":
            mood = "Waiting for full option-chain data"
            direction = bias
        elif total_call or total_put:
            if pcr != "" and pcr < 0.85:
                mood = "Mild Bearish to Range-Bound"
                direction = "Slight Bearish Bias"
            elif pcr != "" and pcr > 1.15:
                mood = "Supportive / Bullish Bias"
                direction = "Slight Bullish Bias"
            else:
                mood = "Range-Bound / Balanced"
                direction = "Neutral to Range-Bound"
        else:
            mood = "Waiting for OI data"
            direction = bias
        support, resistance = self._support_resistance(rows)
        strategy = "Prefer defined-risk spreads; avoid aggressive naked buying" if premium_risk == "High" else "Use final strategy suitability and risk approval gates"
        action = "Wait for breakout confirmation or pullback"
        if data_status != "LIVE_FULL":
            action = "Treat as observe-only; wait for full live option-chain confirmation before trade use"
        if data_status == "NO_CHAIN_DATA":
            strategy = "No strategy suggestion without live option-chain data"
        explanation_parts: List[str] = []
        if pcr != "":
            explanation_parts.append(f"PCR {pcr} shows {'call-side pressure' if pcr < 1 else 'put-side support'}." )
        if total_call or total_put:
            explanation_parts.append("OI pressure is read from captured CE/PE contracts only; missing strikes are not filled with dummy data.")
        if premium_risk == "High":
            explanation_parts.append("High IV/theta means option buying can lose even when direction is broadly correct unless the move is fast.")
        if data_status != "LIVE_FULL":
            explanation_parts.append("Data quality is not full-ladder yet, so this panel remains observe-only and should not drive entries/exits alone.")
        if not explanation_parts:
            explanation_parts.append("Live option-chain/OI/Greeks records have not been captured yet for this filter.")
        confidence = 0
        if rows:
            confidence += min(40, len(rows) * 4)
        if total_call or total_put:
            confidence += 20
        if any(r.get("call_iv") or r.get("put_iv") for r in rows):
            confidence += 15
        if data_status == "LIVE_FULL":
            confidence += 25
        confidence = min(95, confidence)
        return {
            "timestamp": _first(pred.get("timestamp"), dec.get("timestamp"), default=datetime.now().isoformat(timespec="seconds")),
            "instrument": symbol,
            "market_mood": mood,
            "direction_bias": direction,
            "oi_interpretation": "Call writing stronger above ATM; put support weaker" if pcr != "" and pcr < 1 else ("Put side support stronger" if pcr != "" else "Waiting for OI capture"),
            "greeks_interpretation": "High IV and negative theta create premium headwind for buyers" if premium_risk == "High" else "Waiting for richer Greeks evidence" if premium_risk.startswith("Waiting") else "Greeks risk is moderate; still use final gates",
            "support_zone": support,
            "resistance_zone": resistance,
            "premium_risk": premium_risk,
            "expiry_risk": expiry_risk,
            "suggested_strategy": strategy,
            "action": action,
            "confidence_score": confidence,
            "simple_explanation": " ".join(explanation_parts),
            "tags": [mood, premium_risk, expiry_risk, data_status, "OBSERVE_ONLY"],
        }

    def _support_resistance(self, rows: List[Dict[str, Any]]) -> Tuple[str, str]:
        if not rows:
            return "", ""
        ordered = sorted(rows, key=lambda r: _f(r.get("strike"), 0))
        midpoint = len(ordered) // 2
        lower = ordered[:midpoint+1]
        upper = ordered[midpoint:]
        support_row = max(lower, key=lambda r: _f(r.get("put_oi"), 0), default={})
        resistance_row = max(upper, key=lambda r: _f(r.get("call_oi"), 0), default={})
        return str(support_row.get("strike", "")), str(resistance_row.get("strike", ""))

    def _strike_insights(self, rows: List[Dict[str, Any]], atm: Any, max_pain: Any, mood: Dict[str, Any]) -> List[Dict[str, Any]]:
        out = []
        for r in rows:
            out.append({
                "instrument": r.get("instrument"), "expiry": r.get("expiry"), "strike": r.get("strike"), "zone": "ATM" if str(r.get("strike")) == str(atm) else r.get("moneyness"), "data_quality": r.get("data_quality"),
                "call_ltp": r.get("call_ltp"), "put_ltp": r.get("put_ltp"), "call_oi": r.get("call_oi"), "put_oi": r.get("put_oi"), "call_oi_change_pct": r.get("call_oi_change_pct"), "put_oi_change_pct": r.get("put_oi_change_pct"),
                "iv_call_put": f"{r.get('call_iv','')} / {r.get('put_iv','')}", "delta_call_put": f"{r.get('call_delta','')} / {r.get('put_delta','')}", "theta_call_put": f"{r.get('call_theta','')} / {r.get('put_theta','')}", "vega_call_put": f"{r.get('call_vega','')} / {r.get('put_vega','')}", "gamma_call_put": f"{r.get('call_gamma','')} / {r.get('put_gamma','')}",
                "max_pain_relation": "At Max Pain" if max_pain and str(max_pain) == str(r.get("strike")) else (f"Max Pain {max_pain}" if max_pain else "Max pain unavailable"),
                "simple_interpretation": mood.get("simple_explanation"),
                "risk_snapshot": f"Premium: {mood.get('premium_risk')} | Expiry: {mood.get('expiry_risk')}",
                "next_action": mood.get("action"),
            })
        return out

    def _decision_watchlist(self, symbol: str, mood: Dict[str, Any], pcr: Any, ivp: float, theta_risk: str, gamma_risk: str, dec: Dict[str, Any], cand: Dict[str, Any], data_status: str) -> List[Dict[str, Any]]:
        return [{
            "timestamp": _first(dec.get("timestamp"), cand.get("timestamp"), default=datetime.now().isoformat(timespec="seconds")),
            "instrument": symbol,
            "decision_phase": "OBSERVE_ONLY_PENDING_VALIDATION",
            "paper_live_scope": "Visible in PAPER and LIVE dashboards; not a trade trigger by itself.",
            "market_mood": mood.get("market_mood"),
            "pcr": pcr,
            "iv_percentile": ivp if ivp else "",
            "theta_decay_risk": theta_risk,
            "gamma_risk": gamma_risk,
            "premium_risk": mood.get("premium_risk"),
            "data_status": data_status,
            "suggested_gate_future": "After validation, use OI/Greeks as a hard rejection/size-reduction input before risk approval.",
            "excel_export": "Included in dashboard report sheets: Option Chain Pro, Greeks Heat, Market Mood AI, Strike Insights, Option Data Quality.",
            "next_action": mood.get("action"),
        }]
