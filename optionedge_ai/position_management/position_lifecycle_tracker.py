from __future__ import annotations
import json
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional
from uuid import uuid4

from optionedge_ai.contracts.models import TradeLogRecord, SCHEMA_VERSION
from .models import ManagedPosition, PositionLegState, PositionStatus, PositionLifecycleEvent, to_record
from .trade_signature_builder import TradeSignatureBuilder
from optionedge_ai.pricing.position_price_utils import managed_position_trade_entry
from optionedge_ai.execution.paper_trade_lifecycle_truth import PaperTradeLifecycleTruth


class PositionLifecycleTracker:
    """Persistent open-position state tracker.

    Stores open positions in JSON so restarts can recover partial-exit state.
    This is intentionally broker-agnostic and is used by PAPER and LIVE modes.
    """
    def __init__(self, settings: Any):
        self.path = Path(settings.get("position_management.state_path", "data/positions/open_positions.json")) if settings else Path("data/positions/open_positions.json")
        self.events_path = Path(settings.get("position_management.events_path", "data/positions/position_events.jsonl")) if settings else Path("data/positions/position_events.jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.events_path.parent.mkdir(parents=True, exist_ok=True)
        self.signature_builder = TradeSignatureBuilder()
        self.paper_lifecycle_truth = PaperTradeLifecycleTruth(settings)

    def load_open_positions(self) -> List[ManagedPosition]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8") or "[]")
        except Exception:
            return []
        positions = []
        for row in raw:
            row["legs"] = [PositionLegState(**leg) for leg in row.get("legs", [])]
            positions.append(ManagedPosition(**row))
        return positions

    def save_open_positions(self, positions: List[ManagedPosition]) -> None:
        active = [p for p in positions if p.status not in {PositionStatus.CLOSED.value, PositionStatus.ERROR.value} and p.open_quantity > 0]
        self.path.write_text(json.dumps([to_record(p) for p in active], indent=2, default=str), encoding="utf-8")

    def record_open_from_trade(self, result: Any) -> Optional[ManagedPosition]:
        if not isinstance(result, TradeLogRecord):
            return None
        if "OPEN" not in str(result.status).upper():
            return None
        signature = self.signature_builder.build_from_trade(result)
        legs = [PositionLegState.from_option_leg(l, f"{result.trade_id}-L{i+1}") for i, l in enumerate(result.legs)]
        pricing = managed_position_trade_entry(legs)
        qty = int(result.quantity or pricing.get("spread_qty") or sum(l.open_quantity for l in legs))
        entry_spread_value = float(pricing.get("entry_spread_value") or result.entry_price or 0.0)
        # stop_loss/target are usually underlying index levels. Do not compare
        # them with option premium for lifecycle risk; use max paid debit for
        # debit spreads as the conservative option-risk unit.
        risk_per_unit = abs(entry_spread_value) if entry_spread_value else 1.0
        pos = ManagedPosition(
            schema_version=SCHEMA_VERSION,
            trade_id=result.trade_id,
            decision_id=result.decision_id,
            snapshot_id=result.snapshot_id,
            instrument=result.instrument,
            strategy=result.strategy,
            mode=result.mode.value if hasattr(result.mode, 'value') else str(result.mode),
            status=PositionStatus.OPEN.value,
            entry_time=result.timestamp.isoformat() if hasattr(result.timestamp, 'isoformat') else str(result.timestamp),
            legs=legs,
            entry_price=entry_spread_value,
            stop_loss=result.stop_loss,
            target=result.target,
            initial_quantity=qty,
            open_quantity=qty,
            rr_ratio=float(result.rr_ratio or 0.0),
            risk_per_unit=risk_per_unit,
            initial_risk_amount=risk_per_unit * max(qty, 1),
            current_stop=result.stop_loss,
            metadata={
                "source_status": result.status,
                "lifecycle_state": getattr(result, "lifecycle_state", "PAPER_OPEN"),
                "lot_size": self._infer_lot_size(legs),
                "entry_spread_value": entry_spread_value,
                "current_spread_value": getattr(result, "current_spread_value", entry_spread_value),
                "sl_spread_value": getattr(result, "sl_spread_value", result.stop_loss),
                "target_spread_value": getattr(result, "target_spread_value", result.target),
                "spread_qty": qty,
                "requested_quantity": getattr(result, "requested_quantity", qty),
                "approved_quantity": getattr(result, "approved_quantity", qty),
                "final_trade_quantity": getattr(result, "final_trade_quantity", qty),
                "remaining_quantity": getattr(result, "remaining_quantity", qty),
                "leg_qty_total": int(pricing.get("leg_qty_total") or 0),
                "gross_abs_premium": float(pricing.get("gross_abs_premium") or 0.0),
                "capital_blocked": float(getattr(result, "capital_blocked", 0.0) or 0.0),
                "capital_released": 0.0,
                "max_loss": getattr(result, "max_loss", None),
                "max_profit": getattr(result, "max_profit", None),
                "protection_status": getattr(result, "protection_status", "ATTACHED"),
                "fill_verified": getattr(result, "fill_verified", "YES"),
                "sl_verified": getattr(result, "sl_verified", "YES"),
                "target_verified": getattr(result, "target_verified", "YES"),
                "pnl_reliability": getattr(result, "pnl_reliability", "OK"),
                "open_closed_truth": "PAPER_OPEN_UNBOOKED",
                **signature.to_dict(),
            },
            trade_signature=signature.trade_signature,
            exposure_signature=signature.exposure_signature,
            direction=signature.direction,
            strategy_family=signature.strategy_family,
        )
        positions = [p for p in self.load_open_positions() if p.trade_id != pos.trade_id]
        positions.append(pos)
        self.save_open_positions(positions)
        self.append_event(pos, "DECISION_APPROVED", "DECISION_APPROVED", "Decision approved for PAPER lifecycle", {"decision_id": pos.decision_id})
        self.append_event(pos, "PAPER_ORDER_PLANNED", "PAPER_ORDER_PLANNED", "PAPER order plan accepted from executable spread truth", {"capital_blocked": pos.metadata.get("capital_blocked")})
        self.append_event(pos, "PAPER_ENTERED", "PAPER_ENTERED", f"PAPER entry filled with strategy qty {qty}", {"entry_spread_value": entry_spread_value})
        self.append_event(pos, "PROTECTION_ATTACHED", "PROTECTION_ATTACHED", "Paper SL/target spread protection attached", {"sl_spread_value": pos.metadata.get("sl_spread_value"), "target_spread_value": pos.metadata.get("target_spread_value")})
        self.append_event(pos, "POSITION_OPENED", "PAPER_OPEN", f"Position opened with qty {qty}")
        return pos

    def apply_exit_fill(self, trade_id: str, exit_qty: int, avg_exit_price: float, reason: str) -> Optional[ManagedPosition]:
        """Apply a confirmed strategy-unit exit fill to position and legs.

        ``exit_qty`` is a strategy-unit quantity, not a shared sum across legs.
        For a 2-leg spread with 30 open quantity per leg, an exit_qty of 30
        reduces every open leg by 30 and closes the whole spread.  This prevents
        the dangerous stale-leg state where position.open_quantity falls but
        leg.open_quantity continues to show full exposure.
        """
        positions = self.load_open_positions()
        found = None
        for p in positions:
            if p.trade_id != trade_id:
                continue
            before_open_qty = max(0, int(p.open_quantity or 0))
            qty = min(max(0, int(exit_qty or 0)), before_open_qty)
            if qty <= 0:
                continue
            p.realized_pnl += self._estimate_exit_pnl(p, qty, avg_exit_price)
            leg_reductions = self._reduce_leg_open_quantities(p, qty, before_open_qty, avg_exit_price)
            p.open_quantity = max(0, before_open_qty - qty)
            if p.open_quantity <= 0:
                p.status = PositionStatus.CLOSED.value
            else:
                p.status = PositionStatus.PARTIALLY_CLOSED.value
            p.metadata = dict(p.metadata or {})
            released = float((p.metadata or {}).get("capital_blocked", 0.0) or 0.0) if p.open_quantity <= 0 else 0.0
            p.metadata.update({
                "last_exit_price": float(avg_exit_price or 0.0),
                "last_exit_qty": qty,
                "last_exit_reason": reason,
                "exit_reason": reason,
                "leg_open_quantity_sync": "UPDATED",
                "last_leg_reductions": leg_reductions,
                "capital_released": released,
                "open_closed_truth": "PAPER_CLOSED_BOOKED" if p.open_quantity <= 0 else "PAPER_PARTIAL_OPEN_UNBOOKED",
                "booked_pnl": round(float(p.realized_pnl or 0.0), 2),
                "unrealized_pnl": round(float(p.unrealized_pnl or 0.0), 2),
            })
            found = p
            self.append_event(
                p,
                "PARTIAL_EXIT_FILLED" if p.open_quantity else "POSITION_CLOSED",
                p.status,
                reason,
                {"exit_qty": qty, "avg_exit_price": avg_exit_price, "leg_reductions": leg_reductions},
            )
            break
        if found:
            self.save_open_positions(positions)
        return found

    def mark_stage_complete(self, trade_id: str, stage_name: str) -> None:
        positions = self.load_open_positions()
        for p in positions:
            if p.trade_id == trade_id and stage_name not in p.scale_out_completed:
                p.scale_out_completed.append(stage_name)
        self.save_open_positions(positions)

    def append_event(self, p: ManagedPosition, event_type: str, status: str, message: str, metadata: Dict[str, Any] | None = None) -> PositionLifecycleEvent:
        ev = PositionLifecycleEvent(SCHEMA_VERSION, datetime.now().isoformat(), f"PEV-{uuid4().hex[:10]}", p.trade_id, p.decision_id, p.instrument, event_type, status, message, metadata or {})
        with self.events_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(to_record(ev), default=str, ensure_ascii=False) + "\n")
        return ev


    def unsafe_open_position_reason(self, p: ManagedPosition) -> str:
        return self.paper_lifecycle_truth.unsafe_open_position_reason(p)

    def unsafe_open_positions(self) -> List[Dict[str, Any]]:
        rows: List[Dict[str, Any]] = []
        for p in self.load_open_positions():
            reason = self.unsafe_open_position_reason(p)
            if reason:
                rows.append({"trade_id": p.trade_id, "decision_id": p.decision_id, "instrument": p.instrument, "reason": reason, "status": p.status})
        return rows

    def validate_transition(self, current_status: str, new_status: str) -> bool:
        allowed = {
            "DECISION_APPROVED": {"PAPER_ORDER_PLANNED", "PAPER_REJECTED", "PAPER_ERROR"},
            "PAPER_ORDER_PLANNED": {"PAPER_ENTERED", "PAPER_REJECTED", "PAPER_ERROR"},
            "PAPER_ENTERED": {"PAPER_OPEN", "PROTECTION_ATTACHED", "PROTECTION_MISSING", "PAPER_ERROR"},
            "PROTECTION_ATTACHED": {"PAPER_OPEN", "EXIT_PENDING", "PAPER_CLOSED", "PROTECTION_MISSING"},
            "PROTECTION_MISSING": {"EXIT_PENDING", "PAPER_CLOSED", "PAPER_ERROR"},
            "PAPER_OPEN": {"EXIT_PENDING", "PAPER_CLOSED", "PROTECTION_MISSING", "PAPER_ERROR"},
            "EXIT_PENDING": {"PAPER_CLOSED", "PAPER_ERROR"},
            "OPEN": {"EXIT_PENDING", "PAPER_CLOSED", "PROTECTION_MISSING", "CLOSED", "ERROR"},
            "CLOSED": set(),
            "PAPER_CLOSED": set(),
        }
        return new_status in allowed.get(str(current_status or ""), set())

    def reject_invalid_transition(self, p: ManagedPosition, new_status: str, reason: str) -> None:
        self.append_event(p, "INVALID_LIFECYCLE_TRANSITION", str(p.status), reason, {"attempted_status": new_status})


    def _reduce_leg_open_quantities(self, p: ManagedPosition, exit_qty: int, before_open_qty: int, avg_exit_price: float) -> List[Dict[str, Any]]:
        reductions: List[Dict[str, Any]] = []
        if before_open_qty <= 0:
            return reductions
        full_exit = exit_qty >= before_open_qty
        ratio = min(1.0, max(0.0, float(exit_qty) / float(before_open_qty)))
        for leg in p.legs:
            old_open = max(0, int(leg.open_quantity or 0))
            if old_open <= 0:
                reductions.append({"leg_id": leg.leg_id, "old_open_quantity": old_open, "closed_quantity": 0, "new_open_quantity": old_open})
                continue
            close_qty = old_open if full_exit else min(old_open, max(0, int(round(old_open * ratio))))
            # Avoid a zero reduction on tiny partial exits.
            if close_qty <= 0 and exit_qty > 0:
                close_qty = min(old_open, exit_qty)
            leg.open_quantity = max(0, old_open - close_qty)
            # For multi-leg spread lifecycle accounting, realized P&L is booked at
            # strategy level using avg_exit_price.  Leg realized_pnl is diagnostic.
            leg.average_exit_price = float(avg_exit_price or 0.0)
            reductions.append({
                "leg_id": leg.leg_id,
                "tradingsymbol": leg.tradingsymbol,
                "old_open_quantity": old_open,
                "closed_quantity": close_qty,
                "new_open_quantity": leg.open_quantity,
            })
        return reductions

    def _estimate_exit_pnl(self, p: ManagedPosition, qty: int, exit_price: float) -> float:
        if not p.legs:
            return 0.0
        # Exit price must be a strategy-unit spread value. Older callers may pass
        # a single-leg average; this remains a conservative fallback but all new
        # PAPER/LIVE paths should pass current_spread_value.
        return round((float(exit_price) - float(p.entry_price)) * qty, 2)

    def _infer_lot_size(self, legs: List[PositionLegState]) -> int:
        sizes = [int(l.lot_size or 0) for l in legs if l.lot_size]
        return sizes[0] if sizes else 1
