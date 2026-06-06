from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any, Dict

from .models import first, instrument_of, safe_float, safe_int
from .action_command_gateway import MuteSetupStore


class TelegramAdvancedApprovalBuilder:
    """Builds and interprets richer approval actions without bypassing safety."""

    ACTIONS = ("YES", "NO", "PAPER_ONLY", "REDUCE_QTY", "DETAILS", "MUTE_SETUP")

    def __init__(self, config: Dict[str, Any] | None = None):
        cfg = config or {}
        self.signal_ttl_minutes = safe_int(cfg.get("signal_ttl_minutes"), 8)
        self.revalidate_before_execution = bool(cfg.get("revalidate_before_execution", True))
        self.reduced_qty_pct = safe_float(cfg.get("reduced_qty_pct", 50.0), 50.0)
        self.mute_store = MuteSetupStore(cfg.get("mute_store_path", "data/state/muted_setups.json"))

    def preview(self, decision: Dict[str, Any], data_quality: Dict[str, Any], liquidity: Dict[str, Any], loss_state: Dict[str, Any], chart_snapshot: Dict[str, Any] | None = None) -> Dict[str, Any]:
        confidence = safe_float(first(decision.get("trade_quality_score"), decision.get("score"), decision.get("final_score"), default=0.0))
        risk_amount = first(decision.get("risk"), decision.get("max_loss"), decision.get("risk_amount"), default="Config driven")
        reward = first(decision.get("expected_reward"), decision.get("target_reward"), decision.get("target"), default="Config driven")
        dq = data_quality.get("overall_status", "UNKNOWN")
        liq = liquidity.get("overall_status", "UNKNOWN")
        lp = loss_state.get("status", "UNKNOWN")
        created_at = str(first(decision.get("timestamp"), decision.get("created_at"), default=datetime.now().isoformat(timespec="seconds")))
        expiry = (datetime.now() + timedelta(minutes=self.signal_ttl_minutes)).isoformat(timespec="seconds")
        expired = self._expired(created_at)
        action_hint = "YES requires revalidation" if self.revalidate_before_execution else "YES allowed by confirmation gate"
        if expired:
            action_hint = "Approval expired; re-scan before execution."
        if dq == "BLOCK" or liq == "BLOCK" or lp == "BLOCK":
            action_hint = "NO recommended; safety gate is blocking."
        title = f"{instrument_of(decision) or decision.get('instrument', 'Selected Symbol')} {first(decision.get('selected_strategy'), decision.get('strategy'), decision.get('candidate_strategy'), default='Trade Setup')}"
        text = "\n".join([
            title, "", f"Risk: {risk_amount}", f"Reward: {reward}", f"Confidence: {round(confidence, 2)}",
            f"Data Quality: {dq}", f"Liquidity: {liq}", f"Loss Control: {lp}", f"Signal Expiry: {expiry}", "",
            "Actions: YES | NO | PAPER_ONLY | REDUCE_QTY | DETAILS | MUTE_SETUP",
        ])
        return {
            "instrument": instrument_of(decision),
            "strategy": first(decision.get("selected_strategy"), decision.get("strategy"), decision.get("candidate_strategy"), default=""),
            "risk": risk_amount,
            "reward": reward,
            "confidence": round(confidence, 2),
            "data_quality": dq,
            "liquidity": liq,
            "loss_control": lp,
            "actions": list(self.ACTIONS),
            "action_hint": action_hint,
            "signal_ttl_minutes": self.signal_ttl_minutes,
            "signal_expires_at": expiry,
            "expired": expired,
            "revalidate_before_execution": self.revalidate_before_execution,
            "reduced_quantity_pct": self.reduced_qty_pct,
            "chart_snapshot_path": (chart_snapshot or {}).get("snapshot_path", ""),
            "message_preview": text,
        }

    def interpret_action(self, action: str, decision: Dict[str, Any]) -> Dict[str, Any]:
        action = str(action or "").upper().strip()
        if action not in self.ACTIONS:
            return {"status": "REJECTED", "action": action, "reason": "Unsupported Telegram action."}
        if action == "YES":
            return {"status": "REVALIDATE_REQUIRED" if self.revalidate_before_execution else "APPROVED", "action": action, "execution_mode": first(decision.get("mode"), default="CURRENT"), "quantity_multiplier": 1.0}
        if action == "PAPER_ONLY":
            return {"status": "APPROVED_FOR_PAPER_ONLY", "action": action, "execution_mode": "PAPER", "quantity_multiplier": 1.0}
        if action == "REDUCE_QTY":
            return {"status": "APPROVED_WITH_REDUCED_QTY", "action": action, "execution_mode": first(decision.get("mode"), default="CURRENT"), "quantity_multiplier": round(self.reduced_qty_pct/100.0, 2)}
        if action == "MUTE_SETUP":
            key = self._setup_key(decision)
            muted = self.mute_store.mute(key, instrument_of(decision) or "ALL")
            return {"status": "MUTED", "action": action, "setup_key": key, "mute": muted}
        if action == "DETAILS":
            return {"status": "DETAILS_REQUESTED", "action": action, "detail_scope": "risk,data_quality,liquidity,chart_snapshot"}
        return {"status": "REJECTED_BY_USER", "action": action, "execution_mode": "NONE"}

    def _setup_key(self, decision: Dict[str, Any]) -> str:
        return "|".join(str(x) for x in [instrument_of(decision), first(decision.get("strategy"), decision.get("selected_strategy"), decision.get("candidate_strategy"), default="UNKNOWN"), first(decision.get("direction"), decision.get("final_direction"), default="UNKNOWN")])

    def _expired(self, created_at: str) -> bool:
        try:
            ts = datetime.fromisoformat(created_at[:19])
            return datetime.now() - ts > timedelta(minutes=self.signal_ttl_minutes)
        except Exception:
            return False
