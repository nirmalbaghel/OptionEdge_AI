from __future__ import annotations

from typing import Any, Dict, List

from .utils import safe_float


class TradeFailureAnalyzer:
    """Classifies post-trade loss reasons for the dashboard learning loop."""

    REASONS = (
        "Wrong direction", "Late entry", "Strategy mismatch", "Premium decay", "Fake breakout", "SL too tight", "Exit delayed", "Low liquidity", "MTF conflict ignored", "Option premium unsafe"
    )

    def analyze(self, trade_record: Dict[str, Any]) -> Dict[str, Any]:
        pnl = safe_float(trade_record.get("net_pnl", trade_record.get("pnl", 0)), 0)
        reason_text = " ".join(str(trade_record.get(k, "")) for k in ("exit_reason", "reason", "primary_reject_reason", "human_explanation", "notes")).lower()
        tags: List[str] = []
        if pnl >= 0:
            tags.append("Not a loss")
        if "theta" in reason_text or "decay" in reason_text or "premium" in reason_text:
            tags.append("Premium decay")
        if "fake" in reason_text or "breakout" in reason_text or "wick" in reason_text:
            tags.append("Fake breakout")
        if "late" in reason_text or "time" in reason_text:
            tags.append("Late entry" if "entry" in reason_text else "Exit delayed")
        if "sl" in reason_text or "stop" in reason_text:
            tags.append("SL too tight")
        if "liquidity" in reason_text or "spread" in reason_text:
            tags.append("Low liquidity")
        if "mtf" in reason_text or "alignment" in reason_text:
            tags.append("MTF conflict ignored")
        if "strategy" in reason_text or "regime" in reason_text:
            tags.append("Strategy mismatch")
        if pnl < 0 and not tags:
            tags.append("Wrong direction")
        should_block = pnl < 0 and any(x in tags for x in {"Strategy mismatch", "Premium decay", "Fake breakout", "MTF conflict ignored", "Option premium unsafe"})
        return {
            "trade_id": trade_record.get("trade_id"),
            "instrument": trade_record.get("instrument") or trade_record.get("symbol"),
            "strategy": trade_record.get("strategy") or trade_record.get("selected_strategy"),
            "net_pnl": pnl,
            "loss_reasons": tags,
            "should_block_next_time": should_block,
            "improvement_suggestion": self._suggest(tags),
        }

    def _suggest(self, tags: List[str]) -> str:
        if "MTF conflict ignored" in tags:
            return "Make 30m/15m direction gate mandatory before 5m setup approval."
        if "Premium decay" in tags:
            return "Block option buying when IV is high and 1m/3m momentum is weak."
        if "Fake breakout" in tags:
            return "Require 5m close + retest or OI confirmation before breakout entries."
        if "Strategy mismatch" in tags:
            return "Allow strategy only when market regime explicitly supports it."
        if "Low liquidity" in tags:
            return "Raise liquidity and spread score thresholds before strike selection."
        if "SL too tight" in tags:
            return "Use structure-based stop instead of fixed candle noise stop."
        return "Review direction, entry timing, and exit discipline before reusing this setup."
