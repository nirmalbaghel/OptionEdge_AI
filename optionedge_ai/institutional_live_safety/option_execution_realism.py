from __future__ import annotations

from typing import Any, Dict, Iterable, List

from .models import GateDecision, GateStatus, Severity, first, instrument_of, safe_float, safe_int


class RealisticOptionFillSimulator:
    """Estimates whether a historical/live option entry price was executable.

    v11.28.23 adds a premium candle path estimator that evaluates whether SL or
    target would realistically be hit inside minute candles rather than relying
    only on close-to-close approximation.
    """

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.default_slippage_pct = safe_float(cfg.get("default_slippage_pct"), 0.20)
        self.shock_spread_multiplier = safe_float(cfg.get("spread_shock_multiplier"), 1.5)
        self.min_volume = safe_int(cfg.get("min_option_volume"), 100)
        self.max_spread_pct = safe_float(cfg.get("max_spread_pct"), 1.2)
        self.brokerage_per_order = safe_float(cfg.get("brokerage_per_order"), 20.0)
        self.stt_pct_sell = safe_float(cfg.get("stt_pct_sell"), 0.0625) / 100.0
        self.default_sl_pct = safe_float(cfg.get("default_stop_loss_pct"), 18.0)
        self.default_target_pct = safe_float(cfg.get("default_target_pct"), 32.0)

    def evaluate(self, option_rows: Iterable[Dict[str, Any]], trades: Iterable[Dict[str, Any]], symbol: str = "ALL") -> Dict[str, Any]:
        rows = [r for r in option_rows if self._match_symbol(r, symbol)]
        sample = rows[-150:]
        checks = [self._score_row(row) for row in sample[-20:]]
        if not checks:
            checks = [GateDecision("Option Fill Realism", GateStatus.UNKNOWN, 55.0, "No option premium rows available for selected symbol/date.", "Fetch option replay data before trusting historical P&L.", Severity.WARNING)]
        path = self.estimate_path(sample)
        if path.get("status") == "AMBIGUOUS_SL_TARGET":
            checks.append(GateDecision("Premium Candle Path", GateStatus.WARN, 62.0, "SL and target both touched inside candle path; execution result is ambiguous.", "Use conservative result or lower size.", Severity.WARNING, path))
        elif path.get("status") == "NO_PREMIUM_PATH":
            checks.append(GateDecision("Premium Candle Path", GateStatus.UNKNOWN, 55.0, "Premium candle path cannot be estimated without OHLC rows.", "Fetch option premium replay data.", Severity.WARNING, path))
        else:
            checks.append(GateDecision("Premium Candle Path", GateStatus.PASS, 92.0, "Premium candle path estimate is available.", "Use conservative intrabar hit logic.", evidence=path))
        avg_score = round(sum(c.score for c in checks)/len(checks),2)
        status = GateStatus.BLOCK if any(c.status == GateStatus.BLOCK for c in checks) else (GateStatus.WARN if any(c.status != GateStatus.PASS for c in checks) else GateStatus.PASS)
        fills = [self._simulated_fill(r) for r in sample[-50:]]
        return {"symbol": symbol, "overall_status": status.value, "overall_score": avg_score, "checks": [c.to_dict() for c in checks[-25:]], "simulated_fills": fills, "premium_path_estimate": path}

    def estimate_path(self, rows: List[Dict[str, Any]], entry_price: float | None = None, stop_loss: float | None = None, target: float | None = None) -> Dict[str, Any]:
        if not rows:
            return {"status": "NO_PREMIUM_PATH", "message": "No option premium OHLC rows."}
        first_close = safe_float(first(rows[0].get("close"), rows[0].get("ltp"), rows[0].get("open"), default=0.0))
        entry = safe_float(entry_price, 0.0) or first_close
        if entry <= 0:
            return {"status": "NO_PREMIUM_PATH", "message": "Entry premium unavailable."}
        sl = safe_float(stop_loss, 0.0) or round(entry * (1 - self.default_sl_pct/100.0), 2)
        tgt = safe_float(target, 0.0) or round(entry * (1 + self.default_target_pct/100.0), 2)
        for row in rows:
            hi = safe_float(first(row.get("high"), row.get("High"), row.get("ltp"), row.get("close"), default=0.0))
            lo = safe_float(first(row.get("low"), row.get("Low"), row.get("ltp"), row.get("close"), default=0.0))
            ts = first(row.get("timestamp"), row.get("date"), default="")
            hit_tgt = hi >= tgt if tgt else False
            hit_sl = lo <= sl if sl else False
            if hit_tgt and hit_sl:
                return {"status": "AMBIGUOUS_SL_TARGET", "entry": entry, "stop_loss": sl, "target": tgt, "hit_time": ts, "conservative_result": "STOP_LOSS_FIRST", "reason": "Both target and SL lie inside same candle high-low range."}
            if hit_sl:
                return {"status": "STOP_LOSS_HIT", "entry": entry, "stop_loss": sl, "target": tgt, "hit_time": ts, "conservative_result": "LOSS"}
            if hit_tgt:
                return {"status": "TARGET_HIT", "entry": entry, "stop_loss": sl, "target": tgt, "hit_time": ts, "conservative_result": "PROFIT"}
        last_close = safe_float(first(rows[-1].get("close"), rows[-1].get("ltp"), default=entry))
        return {"status": "NO_HIT", "entry": entry, "stop_loss": sl, "target": tgt, "last_close": last_close, "estimated_points": round(last_close-entry, 2)}

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == "ALL":
            return True
        inst = instrument_of(row)
        return not inst or inst == symbol.upper()

    def _score_row(self, row: Dict[str, Any]) -> GateDecision:
        spread = safe_float(first(row.get("spread_pct"), row.get("bid_ask_spread_pct"), default=0.0))
        vol = safe_int(first(row.get("volume"), row.get("option_volume"), default=0))
        if spread > self.max_spread_pct:
            return GateDecision("Bid/Ask Spread", GateStatus.BLOCK, 30.0, f"Spread {spread}% is too wide.", "Reject or switch strike.", Severity.CRITICAL, row)
        if vol and vol < self.min_volume:
            return GateDecision("Option Liquidity", GateStatus.WARN, 65.0, f"Volume {vol} is below preferred level.", "Use reduced quantity or avoid.", Severity.WARNING, row)
        return GateDecision("Option Fill Realism", GateStatus.PASS, 95.0, "Spread and liquidity are acceptable.", "OK", evidence=row)

    def _simulated_fill(self, row: Dict[str, Any]) -> Dict[str, Any]:
        bid = safe_float(row.get("bid")); ask = safe_float(row.get("ask"))
        close = safe_float(first(row.get("close"), row.get("ltp"), default=0.0))
        spread = abs(ask-bid) if bid and ask else close * self.default_slippage_pct / 100.0
        entry_buy = ask if ask else close + spread/2
        entry_sell = bid if bid else close - spread/2
        shock_buy = entry_buy + spread * (self.shock_spread_multiplier - 1.0)
        charges = round(self.brokerage_per_order * 2 + max(entry_sell, 0) * self.stt_pct_sell, 2)
        return {"timestamp": first(row.get("timestamp"), row.get("date"), default=""), "instrument": instrument_of(row), "tradingsymbol": first(row.get("tradingsymbol"), row.get("symbol"), default=""), "close": close, "realistic_buy_entry": round(entry_buy, 2), "realistic_sell_exit": round(entry_sell, 2), "shock_buy_entry": round(shock_buy, 2), "estimated_charges": charges, "volume": first(row.get("volume"), row.get("option_volume"), default="")}
