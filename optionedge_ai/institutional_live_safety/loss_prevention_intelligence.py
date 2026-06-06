from __future__ import annotations

from typing import Any, Dict, Iterable, List

from .models import GateDecision, GateStatus, Severity, first, instrument_of, pnl_of, safe_float, safe_int


class LossPreventionIntelligence:
    """Small-capital-first layer to stop bad-day and revenge behavior."""

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.max_losses_per_day = safe_int(cfg.get("max_losses_per_day"), 2)
        self.max_trades_per_day = safe_int(cfg.get("max_trades_per_day"), 2)
        self.max_daily_loss = safe_float(cfg.get("max_daily_loss"), -900.0)
        self.cooldown_minutes = safe_int(cfg.get("post_loss_cooldown_minutes"), 25)

    def evaluate(self, trades: Iterable[Dict[str, Any]], decisions: Iterable[Dict[str, Any]], candidates: Iterable[Dict[str, Any]], symbol: str = "ALL") -> Dict[str, Any]:
        rows = [r for r in trades if self._match_symbol(r, symbol)]
        losses = [r for r in rows if pnl_of(r) < 0]
        net = round(sum(pnl_of(r) for r in rows), 2)
        checks = [
            self._bad_day_check(rows, losses, net),
            self._overtrading_check(rows),
            self._loss_streak_cooling(rows),
            self._revenge_trade_check(rows, decisions, candidates),
            self._premium_trap_check(candidates),
            self._late_entry_check(decisions, candidates),
            self._confidence_risk_conflict(decisions, candidates),
        ]
        final = GateStatus.BLOCK if any(c.status == GateStatus.BLOCK for c in checks) else (GateStatus.WARN if any(c.status == GateStatus.WARN for c in checks) else GateStatus.PASS)
        return {
            "symbol": symbol,
            "status": final.value,
            "next_trade_allowed": "NO" if final == GateStatus.BLOCK else "YES_WITH_CAUTION" if final == GateStatus.WARN else "YES",
            "message": "No more trades today; small-capital loss prevention is active." if final == GateStatus.BLOCK else "Risk acceptable, but keep position size controlled." if final == GateStatus.WARN else "Loss prevention gates are clean.",
            "checks": [c.to_dict() for c in checks],
        }

    def _match_symbol(self, row: Dict[str, Any], symbol: str) -> bool:
        if not symbol or symbol.upper() == "ALL":
            return True
        inst = instrument_of(row)
        return not inst or inst == symbol.upper()

    def _bad_day_check(self, rows: List[Dict[str, Any]], losses: List[Dict[str, Any]], net: float) -> GateDecision:
        if len(losses) >= self.max_losses_per_day or net <= self.max_daily_loss:
            return GateDecision("Bad Day Detector", GateStatus.BLOCK, 25.0, f"Loss count {len(losses)} / net P&L {net} breached small-capital safety.", "Block new trades and review after session.", Severity.CRITICAL)
        return GateDecision("Bad Day Detector", GateStatus.PASS, 100.0, "Daily loss state is controlled.", "OK")

    def _overtrading_check(self, rows: List[Dict[str, Any]]) -> GateDecision:
        if len(rows) >= self.max_trades_per_day:
            return GateDecision("Overtrading Guard", GateStatus.BLOCK, 30.0, f"{len(rows)} trade(s) already recorded for selected symbol.", "Stop new trades for today.", Severity.CRITICAL)
        return GateDecision("Overtrading Guard", GateStatus.PASS, 100.0, "Trade count is within limit.", "OK")


    def _loss_streak_cooling(self, rows: List[Dict[str, Any]]) -> GateDecision:
        streak = 0
        for row in reversed(rows):
            if pnl_of(row) < 0:
                streak += 1
            else:
                break
        if streak >= max(1, self.max_losses_per_day):
            return GateDecision("Loss Streak Cooling", GateStatus.BLOCK, 20.0, f"Current loss streak is {streak}.", f"Block new entries for at least {self.cooldown_minutes} minutes and continue in PAPER only.", Severity.CRITICAL)
        if streak == 1:
            return GateDecision("Loss Streak Cooling", GateStatus.WARN, 70.0, "One recent loss detected.", "Reduce size and require cleaner confirmation.", Severity.WARNING)
        return GateDecision("Loss Streak Cooling", GateStatus.PASS, 100.0, "No active loss streak.", "OK")

    def _revenge_trade_check(self, rows: List[Dict[str, Any]], decisions: Iterable[Dict[str, Any]], candidates: Iterable[Dict[str, Any]]) -> GateDecision:
        text = " ".join(str(r) for r in list(decisions)[-30:] + list(candidates)[-30:]).lower()
        explicit = any(x in text for x in ("revenge", "recover loss", "force trade", "overtrade", "chasing"))
        last_loss = bool(rows and pnl_of(rows[-1]) < 0)
        if explicit or (last_loss and len(rows) >= self.max_trades_per_day):
            return GateDecision("Revenge Trade Detector", GateStatus.BLOCK, 25.0, "Post-loss/chasing behavior is detected or likely.", "Do not take a recovery trade. Switch to observation or PAPER.", Severity.CRITICAL)
        return GateDecision("Revenge Trade Detector", GateStatus.PASS, 100.0, "No revenge-trade behavior detected.", "OK")

    def _premium_trap_check(self, candidates: Iterable[Dict[str, Any]]) -> GateDecision:
        text = " ".join(str(first(r.get("human_explanation"), r.get("primary_reject_reason"), r.get("reason"), default="")) for r in list(candidates)[-30:]).lower()
        bad_terms = ("premium weak", "iv crush", "theta", "wide spread", "premium trap", "expensive", "not responding")
        if any(t in text for t in bad_terms):
            return GateDecision("Premium Trap Detector", GateStatus.BLOCK, 35.0, "Option premium risk is visible in recent candidate diagnostics.", "Avoid option buying until premium response improves.", Severity.CRITICAL)
        return GateDecision("Premium Trap Detector", GateStatus.PASS, 95.0, "No recent premium-trap phrase detected.", "OK")

    def _late_entry_check(self, decisions: Iterable[Dict[str, Any]], candidates: Iterable[Dict[str, Any]]) -> GateDecision:
        text = " ".join(str(first(r.get("human_explanation"), r.get("primary_reject_reason"), r.get("reason"), default="")) for r in list(decisions)[-20:] + list(candidates)[-20:]).lower()
        if "late entry" in text or "exhaust" in text or "wait for retest" in text:
            return GateDecision("Late Entry Detector", GateStatus.WARN, 62.0, "Setup may be valid but entry timing is late/exhausted.", "Wait for retest or candle reset.", Severity.WARNING)
        return GateDecision("Late Entry Detector", GateStatus.PASS, 95.0, "No late-entry warning detected.", "OK")

    def _confidence_risk_conflict(self, decisions: Iterable[Dict[str, Any]], candidates: Iterable[Dict[str, Any]]) -> GateDecision:
        for row in list(decisions)[-20:] + list(candidates)[-30:]:
            confidence = safe_float(first(row.get("confidence"), row.get("trade_quality_score"), row.get("score"), default=0.0))
            risk = str(first(row.get("risk"), row.get("risk_level"), row.get("premium_risk"), row.get("liquidity_risk"), default="")).upper()
            if confidence >= 80 and any(x in risk for x in ("HIGH", "CRITICAL", "WIDE")):
                return GateDecision("Confidence vs Risk Conflict", GateStatus.WARN, 60.0, "Confidence is high but risk is also high.", "Prefer paper only, reduced quantity, or wait.", Severity.WARNING, {"confidence": confidence, "risk": risk})
        return GateDecision("Confidence vs Risk Conflict", GateStatus.PASS, 100.0, "No high-confidence/high-risk conflict detected.", "OK")
