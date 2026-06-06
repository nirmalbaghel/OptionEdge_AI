from __future__ import annotations

from datetime import datetime
from uuid import uuid4

from optionedge_ai.contracts.models import ExecutionPlan, TradeLogRecord
from optionedge_ai.position_management.trade_signature_builder import TradeSignatureBuilder
from optionedge_ai.pricing.position_price_utils import managed_position_trade_entry
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard
from optionedge_ai.execution.paper_trade_lifecycle_truth import PaperTradeLifecycleTruth


class PaperExecutor:
    def __init__(self, settings=None):
        self.signature_builder = TradeSignatureBuilder()
        self.lot_guard = DynamicLotSizeGuard()
        self.lifecycle_truth = PaperTradeLifecycleTruth(settings)

    """Virtual execution using the real market-data-derived execution plan.

    PAPER mode never places broker orders, but every virtual fill is treated as a
    real audit event for learning: decision_id, trade_id and snapshot_id are
    propagated into SQLite/CSV logs. v11.28.103 additionally requires approved
    executable spread truth before PAPER_OPEN can be created.
    """

    def execute(self, plan: ExecutionPlan) -> TradeLogRecord:
        lot_result = self.lot_guard.assert_plan_valid(plan)
        validation = self.lifecycle_truth.validate_entry(plan)
        if not validation.approved:
            # Fail closed: this remains a PAPER audit record only; no broker path is touched.
            trade_id = f"TRD-PAPER-REJECTED-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}"
            signature = self.signature_builder.build_from_plan(plan)
            return TradeLogRecord(
                trade_id=trade_id,
                timestamp=datetime.now(),
                instrument=plan.instrument,
                strategy=plan.strategy_name,
                mode=plan.mode,
                legs=plan.legs,
                entry_price=None,
                stop_loss=plan.entry.stop_loss,
                target=plan.entry.target,
                quantity=0,
                rr_ratio=plan.risk_reward.rr_ratio,
                status="PAPER_REJECTED",
                exit_reason=validation.reason,
                decision_id=plan.decision_id,
                snapshot_id=f"SNAP-{plan.decision_id}" if plan.decision_id else "NO_SNAPSHOT",
                trade_signature=signature.trade_signature,
                exposure_signature=signature.exposure_signature,
                direction=signature.direction,
                strategy_family=signature.strategy_family,
                expiry=str(getattr(plan.legs[0], "expiry", "")) if plan.legs else "",
                leg_details=validation.diagnostics.get("leg_details", []),
                protection_status="MISSING",
                fill_verified="NO",
                sl_verified="NO",
                target_verified="NO",
                pnl_reliability="UNRELIABLE",
                lifecycle_state="PAPER_REJECTED",
                lifecycle_diagnostics=validation.to_dict(),
            )

        signature = self.signature_builder.build_from_plan(plan)
        pricing = managed_position_trade_entry(plan.legs, strategy=plan.strategy_name)
        qty = int(pricing.get("spread_qty") or 0)
        avg_entry = round(float(pricing.get("entry_spread_value") or 0.0), 4)
        diag = dict(validation.diagnostics)
        trade_id = f"TRD-PAPER-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid4().hex[:8]}"
        return TradeLogRecord(
            trade_id=trade_id,
            timestamp=datetime.now(),
            instrument=plan.instrument,
            strategy=plan.strategy_name,
            mode=plan.mode,
            legs=plan.legs,
            entry_price=avg_entry,
            stop_loss=diag.get("sl_spread_value", plan.entry.stop_loss),
            target=diag.get("target_spread_value", plan.entry.target),
            quantity=qty,
            rr_ratio=plan.risk_reward.rr_ratio,
            status="PAPER_OPEN",
            decision_id=plan.decision_id,
            snapshot_id=f"SNAP-{plan.decision_id}" if plan.decision_id else "NO_SNAPSHOT",
            trade_signature=signature.trade_signature,
            exposure_signature=signature.exposure_signature,
            direction=signature.direction,
            strategy_family=signature.strategy_family,
            expiry=str(getattr(plan.legs[0], "expiry", "")) if plan.legs else "",
            leg_details=diag.get("leg_details", []),
            entry_spread_value=diag.get("entry_spread_value", avg_entry),
            current_spread_value=diag.get("current_spread_value", avg_entry),
            sl_spread_value=diag.get("sl_spread_value"),
            target_spread_value=diag.get("target_spread_value"),
            max_loss=diag.get("max_loss"),
            max_profit=diag.get("max_profit"),
            capital_blocked=float(diag.get("capital_blocked", 0.0) or 0.0),
            requested_quantity=int(diag.get("requested_quantity", qty) or qty),
            approved_quantity=int(diag.get("approved_quantity", qty) or qty),
            final_trade_quantity=int(diag.get("final_trade_quantity", qty) or qty),
            spread_quantity=int(diag.get("spread_quantity", qty) or qty),
            remaining_quantity=int(diag.get("remaining_quantity", qty) or qty),
            protection_status=diag.get("protection_status", "ATTACHED"),
            fill_verified=diag.get("fill_verified", "YES"),
            sl_verified=diag.get("sl_verified", "YES"),
            target_verified=diag.get("target_verified", "YES"),
            pnl_reliability=diag.get("pnl_reliability", "OK"),
            unrealized_pnl=0.0,
            booked_pnl=0.0,
            lifecycle_state="PAPER_OPEN",
            lifecycle_diagnostics=validation.to_dict(),
        )
