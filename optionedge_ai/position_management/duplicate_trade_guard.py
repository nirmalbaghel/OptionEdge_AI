from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from .active_position_index import ActivePositionIndex, ActivePositionRecord
from .trade_signature_builder import TradeSignatureBuilder, TradeSignatureDetails


@dataclass
class DuplicateGuardDecision:
    approved: bool
    status: str
    reason: str
    severity: str
    trade_signature: str
    exposure_signature: str
    direction: str
    strategy_family: str
    matched_trade_id: str = ""
    matched_strategy: str = ""
    matched_instrument: str = ""
    matched_status: str = ""
    diagnostics: Dict[str, Any] = field(default_factory=dict)
    event_id: str = field(default_factory=lambda: f"DTG-{uuid4().hex[:10]}")
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())

    def to_dict(self) -> Dict[str, Any]:
        return {
            "timestamp": self.timestamp,
            "event_id": self.event_id,
            "approved": self.approved,
            "status": self.status,
            "reason": self.reason,
            "severity": self.severity,
            "trade_signature": self.trade_signature,
            "exposure_signature": self.exposure_signature,
            "direction": self.direction,
            "strategy_family": self.strategy_family,
            "matched_trade_id": self.matched_trade_id,
            "matched_strategy": self.matched_strategy,
            "matched_instrument": self.matched_instrument,
            "matched_status": self.matched_status,
            "diagnostics": self.diagnostics,
        }


class DuplicateTradeGuard:
    """Pre-execution exposure guard shared by PAPER and LIVE.

    It blocks repeated entries into the same spread/contract structure and also
    prevents same-direction or opposite-direction exposure when configured. This
    guard must run before the execution adapter so paper mode cannot generate
    fake duplicate rows and live mode cannot send repeated broker orders.
    """

    def __init__(self, settings: Any):
        self.settings = settings
        self.builder = TradeSignatureBuilder()
        self.event_path = Path(settings.get("duplicate_trade_guard.audit_path", "data/positions/duplicate_trade_guard_events.jsonl")) if settings else Path("data/positions/duplicate_trade_guard_events.jsonl")
        self.event_path.parent.mkdir(parents=True, exist_ok=True)

    def evaluate(self, plan: Any, active_index: ActivePositionIndex | None = None) -> DuplicateGuardDecision:
        details = self.builder.build_from_plan(plan)
        if not bool(self._get("duplicate_trade_guard.enabled", True)):
            decision = self._allow(details, "DISABLED", {"message": "duplicate guard disabled by config"})
            self.record(decision, plan)
            return decision
        active_index = active_index or ActivePositionIndex([])
        mode = details.mode
        total_limit = int(self._get("duplicate_trade_guard.max_open_trades_total", 2) or 2)
        per_instrument_limit = int(self._get("duplicate_trade_guard.max_open_trades_per_instrument", 1) or 1)
        if active_index.count_total(mode) >= total_limit:
            return self._block_and_record(plan, details, None, "MAX_OPEN_TRADES_TOTAL_REACHED", {"max_open_trades_total": total_limit, "active_total": active_index.count_total(mode)})
        if active_index.count_instrument(details.instrument, mode) >= per_instrument_limit:
            return self._block_and_record(plan, details, None, "MAX_OPEN_TRADES_PER_INSTRUMENT_REACHED", {"max_open_trades_per_instrument": per_instrument_limit, "active_instrument": active_index.count_instrument(details.instrument, mode)})
        if bool(self._get("duplicate_trade_guard.block_exact_duplicate_legs", True)):
            match = active_index.exact_match(details.trade_signature)
            if match:
                return self._block_and_record(plan, details, match, "DUPLICATE_OPEN_TRADE", {"matched_rule": "exact_trade_signature"})
        if bool(self._get("duplicate_trade_guard.block_same_strategy_same_instrument", True)) and not bool(self._get("duplicate_trade_guard.allow_pyramiding", False)):
            match = active_index.same_strategy_instrument(details)
            if match:
                return self._block_and_record(plan, details, match, "SAME_STRATEGY_ALREADY_OPEN", {"matched_rule": "same_strategy_same_instrument"})
        if bool(self._get("duplicate_trade_guard.block_same_direction_same_instrument", True)) and not bool(self._get("duplicate_trade_guard.allow_add_to_winner", False)):
            match = active_index.same_direction_instrument(details)
            if match:
                return self._block_and_record(plan, details, match, "SAME_DIRECTION_EXPOSURE_ALREADY_OPEN", {"matched_rule": "same_direction_same_instrument"})
        if bool(self._get("duplicate_trade_guard.block_opposite_direction_when_position_open", True)):
            match = active_index.opposite_direction_instrument(details)
            if match:
                return self._block_and_record(plan, details, match, "OPPOSITE_DIRECTION_POSITION_OPEN", {"matched_rule": "opposite_direction_instrument", "required_action": "close_or_flip_policy_required"})
        cooldown = self._cooldown_block(details)
        if cooldown:
            return self._block_and_record(plan, details, None, cooldown[0], cooldown[1])
        decision = self._allow(details, "PASSED", {"active_positions_checked": len(active_index.records)})
        self.record(decision, plan)
        return decision

    def record(self, decision: DuplicateGuardDecision, plan: Any | None = None) -> None:
        payload = decision.to_dict()
        if plan is not None:
            payload.update({
                "decision_id": getattr(plan, "decision_id", "NO_DECISION"),
                "instrument": getattr(plan, "instrument", decision.diagnostics.get("instrument", "")),
                "strategy": getattr(plan, "strategy_name", decision.diagnostics.get("strategy", "")),
                "mode": getattr(getattr(plan, "mode", ""), "value", getattr(plan, "mode", "")),
            })
        with self.event_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False, default=str) + "\n")

    def _cooldown_block(self, details: TradeSignatureDetails) -> Optional[tuple[str, Dict[str, Any]]]:
        seconds = int(self._get("duplicate_trade_guard.same_signal_cooldown_seconds", 600) or 0)
        if seconds <= 0 or not self.event_path.exists():
            return None
        cutoff = datetime.now() - timedelta(seconds=seconds)
        try:
            lines = self.event_path.read_text(encoding="utf-8").splitlines()[-500:]
        except Exception:
            return None
        for line in reversed(lines):
            try:
                row = json.loads(line)
                if row.get("trade_signature") != details.trade_signature:
                    continue
                ts = datetime.fromisoformat(str(row.get("timestamp")))
                if ts >= cutoff and str(row.get("status")) in {"PASSED", "BLOCKED"}:
                    return "SAME_SIGNAL_COOLDOWN_ACTIVE", {"cooldown_seconds": seconds, "last_event_time": row.get("timestamp"), "last_status": row.get("status")}
            except Exception:
                continue
        return None

    def _allow(self, details: TradeSignatureDetails, reason: str, diagnostics: Dict[str, Any]) -> DuplicateGuardDecision:
        diagnostics = {**diagnostics, **details.to_dict()}
        return DuplicateGuardDecision(True, "PASSED", reason, "INFO", details.trade_signature, details.exposure_signature, details.direction, details.strategy_family, diagnostics=diagnostics)

    def _block_and_record(self, plan: Any, details: TradeSignatureDetails, match: ActivePositionRecord | None, reason: str, diagnostics: Dict[str, Any]) -> DuplicateGuardDecision:
        decision = DuplicateGuardDecision(
            approved=False,
            status="BLOCKED",
            reason=reason,
            severity="ERROR" if reason in {"DUPLICATE_OPEN_TRADE", "OPPOSITE_DIRECTION_POSITION_OPEN"} else "WARNING",
            trade_signature=details.trade_signature,
            exposure_signature=details.exposure_signature,
            direction=details.direction,
            strategy_family=details.strategy_family,
            matched_trade_id=getattr(match, "trade_id", "") if match else "",
            matched_strategy=getattr(match, "strategy", "") if match else "",
            matched_instrument=getattr(match, "instrument", "") if match else "",
            matched_status=getattr(match, "status", "") if match else "",
            diagnostics={**diagnostics, **details.to_dict()},
        )
        self.record(decision, plan)
        return decision

    def _get(self, key: str, default: Any = None) -> Any:
        if self.settings is None:
            return default
        return self.settings.get(key, default)
