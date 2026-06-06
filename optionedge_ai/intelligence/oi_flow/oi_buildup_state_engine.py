from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

from .oi_flow_models import OIFlowConfig, OIFlowResult
from .options_flow_state_engine import OptionsFlowStateEngine


def _safe_float(v: Any, default: float = 0.0) -> float:
    try:
        if v in (None, "", "None", "null"):
            return default
        return float(v)
    except Exception:
        return default


def _first(row: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for k in keys:
        v = row.get(k)
        if v not in (None, "", "None", "null"):
            return v
    return default


def _rowdict(item: Any) -> dict[str, Any]:
    if hasattr(item, "to_dict"):
        return dict(item.to_dict())
    if isinstance(item, dict):
        return dict(item)
    return {k: getattr(item, k, None) for k in ("timestamp", "strike", "option_type", "ltp", "oi", "oi_change", "volume", "iv", "bid", "ask", "underlying", "spot")}


class OIFlowStateEngine:
    """Explicit side-aware OI build-up/options-flow state engine.

    It classifies fresh participation versus covering/unwinding using only the
    provided multi-snapshot option-chain rows. If snapshots are missing, it
    returns INSUFFICIENT quickly rather than inventing confidence.
    """

    def __init__(self, config: OIFlowConfig | None = None) -> None:
        self.config = config or OIFlowConfig()
        self.options_flow_state_engine = OptionsFlowStateEngine(self.config)

    def analyze(self, snapshots: Iterable[Any] | None, *, symbol: str = "", spot: float | None = None) -> OIFlowResult:
        rows = [self._normalise(r) for r in list(snapshots or [])]
        rows = [r for r in rows if r]
        if not rows:
            return self._insufficient(symbol, "No option-chain/OI snapshots available")
        groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for r in rows:
            groups[str(r.get("timestamp") or "")].append(r)
        times = sorted([t for t in groups if t])
        if len(times) < self.config.min_snapshots:
            # If published rows already include oi_change, allow single snapshot but downgrade quality.
            has_change = any(abs(_safe_float(r.get("oi_change"))) > 0 for r in rows)
            if not has_change:
                return self._insufficient(symbol, "At least two OI snapshots or explicit oi_change fields are required", source_time=times[-1] if times else "")
        first_rows = groups[times[0]] if times else []
        last_rows = groups[times[-1]] if times else rows
        source_time = times[-1] if times else str(rows[-1].get("timestamp") or "")
        inferred_spot = _safe_float(spot, 0.0) or _safe_float(_first(last_rows[-1], "underlying", "spot", "underlying_price", default=0.0))
        atm = self._nearest_strike(last_rows, inferred_spot)
        near = self._near_atm(last_rows, atm)
        previous = {(r["strike"], r["option_type"]): r for r in first_rows}

        ce_oi_delta = pe_oi_delta = ce_ltp_delta = pe_ltp_delta = ce_vol = pe_vol = ce_iv_delta = pe_iv_delta = 0.0
        state_rows: list[dict[str, Any]] = []
        for r in near:
            key = (r["strike"], r["option_type"])
            p = previous.get(key, {})
            oi_delta = _safe_float(r.get("oi")) - _safe_float(p.get("oi"), _safe_float(r.get("oi")) - _safe_float(r.get("oi_change")))
            ltp_delta = _safe_float(r.get("ltp")) - _safe_float(p.get("ltp"), _safe_float(r.get("ltp")) - _safe_float(r.get("ltp_change")))
            iv_delta = _safe_float(r.get("iv")) - _safe_float(p.get("iv"), _safe_float(r.get("iv")) - _safe_float(r.get("iv_change")))
            volume = _safe_float(r.get("volume"))
            row = {**r, "oi_delta": round(oi_delta, 2), "ltp_delta": round(ltp_delta, 2), "iv_delta": round(iv_delta, 4)}
            state_rows.append(row)
            if r["option_type"] == "CE":
                ce_oi_delta += oi_delta; ce_ltp_delta += ltp_delta; ce_vol += volume; ce_iv_delta += iv_delta
            else:
                pe_oi_delta += oi_delta; pe_ltp_delta += ltp_delta; pe_vol += volume; pe_iv_delta += iv_delta

        ce_base_oi = sum(max(1.0, _safe_float(r.get("oi"))) for r in near if r["option_type"] == "CE") or 1.0
        pe_base_oi = sum(max(1.0, _safe_float(r.get("oi"))) for r in near if r["option_type"] == "PE") or 1.0
        ce_oi_pct = ce_oi_delta / ce_base_oi * 100.0
        pe_oi_pct = pe_oi_delta / pe_base_oi * 100.0
        price_delta = _safe_float(last_rows[-1].get("underlying"), inferred_spot) - _safe_float(first_rows[-1].get("underlying"), inferred_spot) if first_rows else _safe_float(last_rows[-1].get("underlying_change"), 0.0)

        call_writing = self._strength(ce_oi_pct, -ce_ltp_delta, ce_vol)
        put_writing = self._strength(pe_oi_pct, -pe_ltp_delta, pe_vol)
        call_short_cover = self._strength(-ce_oi_pct, ce_ltp_delta, ce_vol)
        put_short_cover = self._strength(-pe_oi_pct, pe_ltp_delta, pe_vol)
        call_unwinding = "ACTIVE" if ce_oi_pct < -self.config.min_oi_change_pct and ce_ltp_delta <= 0 else "NONE"
        put_unwinding = "ACTIVE" if pe_oi_pct < -self.config.min_oi_change_pct and pe_ltp_delta <= 0 else "NONE"

        bullish = 0.0
        bearish = 0.0
        reasons: list[str] = []
        warnings: list[str] = []
        buildup_state = "NEUTRAL"
        # Covering/unwinding is checked before generic writing support so a
        # temporary writer-exit move is not mislabeled as fresh participation.
        if price_delta > 0 and ce_oi_pct < -self.config.min_oi_change_pct:
            buildup_state = "SHORT_COVERING"; bullish += 12; warnings.append("Move is short-covering biased; avoid treating it as fresh trend without zone/volume confirmation")
        elif price_delta < 0 and pe_oi_pct < -self.config.min_oi_change_pct:
            buildup_state = "LONG_UNWINDING"; bearish += 12; warnings.append("Move is long-unwinding biased; avoid treating it as fresh bearish trend without breakdown confirmation")
        elif price_delta > 0 and (ce_oi_pct > self.config.min_oi_change_pct or put_writing > 35):
            buildup_state = "LONG_BUILDUP"; bullish += 28; reasons.append("Price up with CE OI/put-writing participation")
        elif price_delta < 0 and (pe_oi_pct > self.config.min_oi_change_pct or call_writing > 35):
            buildup_state = "SHORT_BUILDUP"; bearish += 28; reasons.append("Price down with PE OI/call-writing participation")

        if call_writing > 45:
            bearish += min(24, call_writing * 0.25); reasons.append("Strong call writing pressure near ATM")
        if put_writing > 45:
            bullish += min(24, put_writing * 0.25); reasons.append("Strong put writing support near ATM")
        if call_short_cover > 45:
            bullish += min(16, call_short_cover * 0.18); warnings.append("CE short covering supports breakout only after price/zone confirmation")
        if put_short_cover > 45:
            bearish += min(16, put_short_cover * 0.18); warnings.append("PE short covering supports breakdown only after demand failure confirmation")

        conflict = "CONFLICT" if bullish >= 18 and bearish >= 18 and abs(bullish - bearish) < self.config.conflict_score_threshold else "NONE"
        if conflict != "NONE":
            warnings.append("OI signals conflict; wait for zone/volume confirmation")
        if bullish - bearish > 12:
            flow_state = "BULLISH_FLOW"
            impact = "INCREASE_BULLISH_CONFIDENCE"
        elif bearish - bullish > 12:
            flow_state = "BEARISH_FLOW"
            impact = "INCREASE_BEARISH_CONFIDENCE"
        else:
            flow_state = "CONFLICT_OR_NEUTRAL"
            impact = "WAIT_FOR_CONFIRMATION" if conflict != "NONE" else "NEUTRAL"
        covering_warning = "YES" if buildup_state in {"SHORT_COVERING", "LONG_UNWINDING"} else "NO"

        side_flow = self.options_flow_state_engine.evaluate(
            state_rows=state_rows,
            price_delta=price_delta,
            ce_oi_pct=ce_oi_pct,
            pe_oi_pct=pe_oi_pct,
            base_buildup_state=buildup_state,
            base_flow_state=flow_state,
            conflict=conflict,
        )
        call_writing = max(call_writing, _safe_float(side_flow.get("call_writing_strength")))
        put_writing = max(put_writing, _safe_float(side_flow.get("put_writing_strength")))
        call_unwinding = str(side_flow.get("call_unwinding_status") or call_unwinding)
        put_unwinding = str(side_flow.get("put_unwinding_status") or put_unwinding)
        call_short_cover_status = str(side_flow.get("call_short_covering") or ("ACTIVE" if call_short_cover > 35 else "NONE"))
        put_short_cover_status = str(side_flow.get("put_short_covering") or ("ACTIVE" if put_short_cover > 35 else "NONE"))
        flow_state = str(side_flow.get("options_flow_state") or flow_state)
        if side_flow.get("trap_risk") == "HIGH" and impact != "WAIT_FOR_CONFIRMATION":
            impact = "WAIT_FOR_CONFIRMATION"
        if side_flow.get("trap_reasons"):
            warnings.extend([f"OI trap risk: {x}" for x in side_flow.get("trap_reasons", [])])
        if side_flow.get("labels"):
            reasons.append("Explicit flow labels: " + ", ".join(side_flow.get("labels", [])))

        confidence = max(0.0, min(100.0, 50 + abs(bullish - bearish) + min(call_writing, put_writing, 20) * 0.1 - (18 if conflict != "NONE" else 0) - (12 if side_flow.get("trap_risk") == "HIGH" else 0)))
        expiry_risk = str(side_flow.get("expiry_adjustment_risk") or self._expiry_risk(last_rows))
        return OIFlowResult(
            symbol=symbol or str(_first(last_rows[-1], "instrument", "symbol", default="UNKNOWN")),
            status="OK",
            oi_data_quality="OK" if len(times) >= self.config.min_snapshots else "PARTIAL_SINGLE_SNAPSHOT_WITH_OI_CHANGE",
            buildup_state=buildup_state,
            options_flow_state=flow_state,
            call_writing_strength=round(call_writing, 2),
            put_writing_strength=round(put_writing, 2),
            call_unwinding_status=call_unwinding,
            put_unwinding_status=put_unwinding,
            call_short_covering=call_short_cover_status,
            put_short_covering=put_short_cover_status,
            oi_wall_shift=self._wall_shift(first_rows, last_rows),
            covering_only_warning=covering_warning,
            expiry_adjustment_risk=expiry_risk,
            oi_signal_conflict=conflict,
            writer_aggression_score=round(max(call_writing, put_writing), 2),
            bullish_score=round(bullish, 2),
            bearish_score=round(bearish, 2),
            confidence=round(confidence, 2),
            decision_impact=impact,
            state_rows=state_rows[-80:],
            warnings=warnings,
            reasons=reasons or [f"OI flow classified as {flow_state}"],
            no_lookahead_source_time=source_time,
        )

    def _normalise(self, item: Any) -> dict[str, Any]:
        r = _rowdict(item)
        opt = str(_first(r, "option_type", "type", "instrument_type", default="")).upper()
        if opt not in {"CE", "PE"}:
            tsym = str(_first(r, "tradingsymbol", "symbol", default="")).upper()
            opt = "CE" if tsym.endswith("CE") or " CE" in tsym else "PE" if tsym.endswith("PE") or " PE" in tsym else ""
        strike = _safe_float(_first(r, "strike", "strike_price", default=0.0))
        if not opt or strike <= 0:
            return {}
        bid = _safe_float(_first(r, "bid", "best_bid", "buy_price", default=0.0))
        ask = _safe_float(_first(r, "ask", "best_ask", "sell_price", default=0.0))
        ltp = _safe_float(_first(r, "ltp", "last_price", "close", default=0.0))
        return {
            "timestamp": str(_first(r, "timestamp", "time", "created_at", "snapshot_time", default="")),
            "instrument": str(_first(r, "instrument", "underlying", default="")),
            "strike": strike,
            "option_type": opt,
            "ltp": ltp,
            "oi": _safe_float(_first(r, "oi", "open_interest", default=0.0)),
            "oi_change": _safe_float(_first(r, "oi_change", "change_in_oi", default=0.0)),
            "ltp_change": _safe_float(_first(r, "ltp_change", "change", default=0.0)),
            "volume": _safe_float(_first(r, "volume", "traded_volume", default=0.0)),
            "iv": _safe_float(_first(r, "iv", "implied_volatility", default=0.0)),
            "iv_change": _safe_float(_first(r, "iv_change", default=0.0)),
            "bid": bid,
            "ask": ask,
            "spread_pct": round((ask - bid) / max(ltp, bid, 1.0) * 100.0, 3) if ask and bid and ask >= bid else 999.0,
            "underlying": _safe_float(_first(r, "underlying", "spot", "underlying_price", default=0.0)),
            "expiry": str(_first(r, "expiry", default="")),
        }

    def _nearest_strike(self, rows: list[dict[str, Any]], spot: float) -> float:
        strikes = sorted({r["strike"] for r in rows})
        if not strikes:
            return 0.0
        if spot <= 0:
            return strikes[len(strikes) // 2]
        return min(strikes, key=lambda x: abs(x - spot))

    def _near_atm(self, rows: list[dict[str, Any]], atm: float) -> list[dict[str, Any]]:
        strikes = sorted({r["strike"] for r in rows})
        if atm not in strikes and strikes:
            atm = min(strikes, key=lambda x: abs(x - atm))
        idx = strikes.index(atm) if atm in strikes else 0
        keep = set(strikes[max(0, idx - self.config.near_atm_strikes): idx + self.config.near_atm_strikes + 1])
        return [r for r in rows if r["strike"] in keep]

    def _strength(self, oi_pct: float, favorable_ltp_delta: float, volume: float) -> float:
        if oi_pct <= 0:
            return 0.0
        score = min(55.0, oi_pct * 4.0)
        if favorable_ltp_delta > 0:
            score += min(25.0, favorable_ltp_delta * 8.0)
        if volume >= self.config.min_volume:
            score += min(20.0, volume ** 0.5)
        return max(0.0, min(100.0, score))

    def _wall_shift(self, first_rows: list[dict[str, Any]], last_rows: list[dict[str, Any]]) -> str:
        def max_oi(rows, opt):
            side = [r for r in rows if r.get("option_type") == opt]
            return max(side, key=lambda r: _safe_float(r.get("oi")), default={}).get("strike")
        if not first_rows or not last_rows:
            return "UNKNOWN"
        ce0, ce1 = max_oi(first_rows, "CE"), max_oi(last_rows, "CE")
        pe0, pe1 = max_oi(first_rows, "PE"), max_oi(last_rows, "PE")
        if ce0 != ce1 or pe0 != pe1:
            return f"CE {ce0}->{ce1}; PE {pe0}->{pe1}"
        return "NO_MAJOR_SHIFT"

    def _expiry_risk(self, rows: list[dict[str, Any]]) -> str:
        expiry = " ".join(str(r.get("expiry") or "") for r in rows).upper()
        return "CHECK_SAME_DAY_EXPIRY" if expiry else "UNKNOWN"

    def _insufficient(self, symbol: str, reason: str, source_time: str = "") -> OIFlowResult:
        return OIFlowResult(
            symbol=symbol or "UNKNOWN",
            status="INSUFFICIENT_DATA",
            oi_data_quality="INSUFFICIENT",
            buildup_state="UNKNOWN",
            options_flow_state="UNKNOWN",
            call_writing_strength=0.0,
            put_writing_strength=0.0,
            call_unwinding_status="UNKNOWN",
            put_unwinding_status="UNKNOWN",
            call_short_covering="UNKNOWN",
            put_short_covering="UNKNOWN",
            oi_wall_shift="UNKNOWN",
            covering_only_warning="UNKNOWN",
            expiry_adjustment_risk="UNKNOWN",
            oi_signal_conflict="UNKNOWN",
            writer_aggression_score=0.0,
            bullish_score=0.0,
            bearish_score=0.0,
            confidence=0.0,
            decision_impact="INSUFFICIENT",
            warnings=[reason],
            reasons=[reason],
            no_lookahead_source_time=source_time,
        )
