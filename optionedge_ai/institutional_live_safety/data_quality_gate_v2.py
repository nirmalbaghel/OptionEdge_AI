from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Iterable, List

from .models import GateDecision, GateStatus, Severity, first, instrument_of, safe_float, safe_int


class PreTradeDataQualityGate:
    """Fail-closed quality gate evaluated before any live/paper approval."""

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.max_tick_age_seconds = safe_int(cfg.get("max_tick_age_seconds"), 8)
        self.max_candle_gap_minutes = safe_int(cfg.get("max_candle_gap_minutes"), 2)
        self.max_option_premium_age_seconds = safe_int(cfg.get("max_option_premium_age_seconds"), 15)
        self.max_oi_age_seconds = safe_int(cfg.get("max_oi_age_seconds"), 180)
        self.max_spread_pct = safe_float(cfg.get("max_spread_pct"), 1.2)
        self.min_websocket_score = safe_float(cfg.get("min_websocket_stability_score"), 70.0)
        self.min_overall_score = safe_float(cfg.get("min_overall_score"), 75.0)

    def evaluate(self, data_quality_events: Iterable[Dict[str, Any]], option_rows: Iterable[Dict[str, Any]], websocket_rows: Iterable[Dict[str, Any]], symbol: str = "ALL") -> Dict[str, Any]:
        events = [r for r in data_quality_events if self._match_symbol(r, symbol)]
        options = [r for r in option_rows if self._match_symbol(r, symbol)]
        ws = list(websocket_rows)
        checks = [
            self._event_check("Latest Tick Freshness", events, ("stale_tick", "tick_stale"), self.max_tick_age_seconds),
            self._event_check("1m Candle Continuity", events, ("missing_candle", "gap"), self.max_candle_gap_minutes),
            self._option_premium_check(options),
            self._oi_check(options),
            self._websocket_check(ws),
            self._spread_check(options),
        ]
        score = round(sum(c.score for c in checks) / len(checks), 2) if checks else 0.0
        blocked = [c for c in checks if c.status == GateStatus.BLOCK]
        warn = [c for c in checks if c.status == GateStatus.WARN]
        final = GateStatus.BLOCK if blocked or score < self.min_overall_score else (GateStatus.WARN if warn else GateStatus.PASS)
        reason = "Data quality is reliable enough for decision gate." if final == GateStatus.PASS else "Trade rejected: data quality is not reliable enough."
        return {
            "symbol": symbol,
            "overall_status": final.value,
            "overall_score": score,
            "decision": "ALLOW" if final == GateStatus.PASS else "BLOCK_OR_WAIT",
            "reason": reason,
            "checks": [c.to_dict() for c in checks],
        }

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == "ALL":
            return True
        inst = instrument_of(row)
        return not inst or inst == symbol.upper()

    def _event_check(self, name: str, rows: List[Dict[str, Any]], bad_terms: tuple[str, ...], limit: int) -> GateDecision:
        bad = []
        for row in rows[-100:]:
            text = " ".join(str(row.get(k, "")) for k in ("event_type", "type", "status", "reason", "message")).lower()
            if any(term in text for term in bad_terms):
                bad.append(row)
        if bad:
            return GateDecision(name, GateStatus.BLOCK, 35.0, f"{len(bad)} recent quality issue(s) detected.", "Wait for clean feed before trading.", Severity.CRITICAL, {"limit": limit, "issues": len(bad)})
        return GateDecision(name, GateStatus.PASS, 100.0, "No recent critical event detected.", "Data acceptable.")

    def _option_premium_check(self, rows: List[Dict[str, Any]]) -> GateDecision:
        stale = [r for r in rows[-50:] if safe_float(first(r.get("premium_age_seconds"), r.get("age_seconds"), default=0.0)) > self.max_option_premium_age_seconds]
        if stale:
            return GateDecision("Option Premium Freshness", GateStatus.BLOCK, 30.0, "Option premium snapshot is stale.", "Refresh option chain/premium before approval.", Severity.CRITICAL, {"stale_rows": len(stale)})
        return GateDecision("Option Premium Freshness", GateStatus.PASS, 100.0, "No stale option premium record found.", "OK")

    def _oi_check(self, rows: List[Dict[str, Any]]) -> GateDecision:
        stale = [r for r in rows[-50:] if safe_float(first(r.get("oi_age_seconds"), r.get("open_interest_age_seconds"), default=0.0)) > self.max_oi_age_seconds]
        if stale:
            return GateDecision("OI Snapshot Freshness", GateStatus.WARN, 65.0, "OI snapshot may be old.", "Allow only if other gates are strong; otherwise wait.", Severity.WARNING, {"stale_rows": len(stale)})
        return GateDecision("OI Snapshot Freshness", GateStatus.PASS, 100.0, "OI snapshot has no stale flag.", "OK")

    def _websocket_check(self, rows: List[Dict[str, Any]]) -> GateDecision:
        if not rows:
            return GateDecision("Websocket Stability", GateStatus.WARN, 70.0, "No websocket recovery record available.", "Continue only if candles are fresh.", Severity.WARNING)
        recent = rows[-20:]
        failures = sum(1 for r in recent if any(x in str(r).upper() for x in ("DISCONNECT", "ERROR", "RECONNECT_FAILED")))
        score = max(0.0, 100.0 - failures * 15.0)
        status = GateStatus.BLOCK if score < self.min_websocket_score else (GateStatus.WARN if failures else GateStatus.PASS)
        return GateDecision("Websocket Stability", status, round(score, 2), f"{failures} recent instability event(s).", "Wait/reconnect if warning or block.", Severity.CRITICAL if status == GateStatus.BLOCK else Severity.WARNING if status == GateStatus.WARN else Severity.INFO)

    def _spread_check(self, rows: List[Dict[str, Any]]) -> GateDecision:
        wide = [r for r in rows[-80:] if safe_float(first(r.get("spread_pct"), r.get("bid_ask_spread_pct"), default=0.0)) > self.max_spread_pct]
        if wide:
            return GateDecision("Spread Quality", GateStatus.BLOCK, 35.0, "Bid/ask spread is too wide for realistic execution.", "Reject or switch strike.", Severity.CRITICAL, {"wide_rows": len(wide), "max_spread_pct": self.max_spread_pct})
        return GateDecision("Spread Quality", GateStatus.PASS, 100.0, "No abnormal spread flag found.", "OK")
