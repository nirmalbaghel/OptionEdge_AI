from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Iterable, List, Optional, Sequence

from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.contracts.models import ExecutionPlan, OptionLeg


@dataclass(frozen=True)
class LegQuantityDiagnostic:
    instrument: str
    tradingsymbol: str
    exchange: str
    transaction: str
    quantity: int
    lot_size: int
    valid: bool
    requested_lots_exact: float
    requested_lots_floor: int
    reason: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "instrument": self.instrument,
            "tradingsymbol": self.tradingsymbol,
            "exchange": self.exchange,
            "transaction": self.transaction,
            "quantity": self.quantity,
            "lot_size": self.lot_size,
            "valid": self.valid,
            "requested_lots_exact": self.requested_lots_exact,
            "requested_lots_floor": self.requested_lots_floor,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class LotValidationResult:
    approved: bool
    action: str
    reason_code: str
    reason_message: str
    mode: str
    requested_lots: int
    approved_lots: int
    executable_quantity: int
    lot_size: int
    leg_count: int
    total_leg_quantity: int
    diagnostics: list[LegQuantityDiagnostic] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "approved": self.approved,
            "action": self.action,
            "reason_code": self.reason_code,
            "reason_message": self.reason_message,
            "mode": self.mode,
            "requested_lots": self.requested_lots,
            "approved_lots": self.approved_lots,
            "lot_size": self.lot_size,
            "executable_quantity": self.executable_quantity,
            "leg_count": self.leg_count,
            "total_leg_quantity": self.total_leg_quantity,
            "display_note": self.display_note,
            "diagnostics": [d.to_dict() for d in self.diagnostics],
            "warnings": list(self.warnings),
        }

    @property
    def display_note(self) -> str:
        if self.leg_count <= 1:
            return f"{self.approved_lots} lot(s) × lot size {self.lot_size} = executable quantity {self.executable_quantity}."
        return (
            f"{self.approved_lots} lot(s) × lot size {self.lot_size} = executable quantity {self.executable_quantity} per leg. "
            f"Total leg quantity {self.total_leg_quantity} is a diagnostic sum across {self.leg_count} legs, not extra lots."
        )


class LotSizeSafetyError(ValueError):
    """Raised when an execution plan violates broker/exchange lot-size rules."""


class DynamicLotSizeGuard:
    """Fail-closed quantity guard for option orders.

    The guard intentionally does not rely on static config lot sizes. It validates
    the lot_size embedded by the broker instrument master/resolver on every leg.
    A plan can proceed only when every order quantity is a positive multiple of
    the resolved contract lot size and every leg in a multi-leg structure uses
    the same number of lots.
    """

    def __init__(self, settings: Any | None = None, *, default_policy: str = "REJECT"):
        self.settings = settings
        self.default_policy = str(default_policy or "REJECT").upper()

    def validate_plan(self, plan: ExecutionPlan, *, mode: str | None = None) -> LotValidationResult:
        legs = list(getattr(plan, "legs", []) or [])
        resolved_mode = self._mode(plan, mode)
        if not legs:
            return LotValidationResult(False, "BLOCK", "NO_LEGS", "Execution plan has no option legs.", resolved_mode, 0, 0, 0, 0, 0, 0)

        diagnostics: list[LegQuantityDiagnostic] = []
        warnings: list[str] = []
        lot_sizes: set[int] = set()
        lots_per_leg: list[int] = []

        for leg in legs:
            qty = abs(int(getattr(leg, "quantity", 0) or 0))
            lot_size = int(getattr(leg, "lot_size", 0) or 0)
            tradingsymbol = str(getattr(leg, "tradingsymbol", "") or "")
            exchange = str(getattr(leg, "exchange", "") or "NFO")
            tx = getattr(getattr(leg, "transaction", ""), "value", getattr(leg, "transaction", ""))
            instrument = str(getattr(leg, "instrument", "") or "")
            if not tradingsymbol:
                diagnostics.append(LegQuantityDiagnostic(instrument, tradingsymbol, exchange, str(tx), qty, lot_size, False, 0.0, 0, "Tradingsymbol unresolved; lot size cannot be trusted."))
                continue
            if lot_size <= 0:
                diagnostics.append(LegQuantityDiagnostic(instrument, tradingsymbol, exchange, str(tx), qty, lot_size, False, 0.0, 0, "Missing broker-resolved lot size."))
                continue
            lot_sizes.add(lot_size)
            exact_lots = qty / lot_size if lot_size else 0.0
            floor_lots = qty // lot_size if lot_size else 0
            valid = qty > 0 and qty % lot_size == 0
            reason = "OK" if valid else f"Invalid quantity {qty}; must be a positive multiple of broker lot size {lot_size}."
            diagnostics.append(LegQuantityDiagnostic(instrument, tradingsymbol, exchange, str(tx), qty, lot_size, valid, round(exact_lots, 6), floor_lots, reason))
            if valid:
                lots_per_leg.append(floor_lots)

        invalid = [d for d in diagnostics if not d.valid]
        if invalid:
            first = invalid[0]
            return LotValidationResult(
                False,
                "BLOCK",
                "INVALID_LOT_MULTIPLE",
                first.reason,
                resolved_mode,
                max([d.requested_lots_floor for d in diagnostics] or [0]),
                0,
                0,
                first.lot_size,
                len(legs),
                sum(abs(int(getattr(l, "quantity", 0) or 0)) for l in legs),
                diagnostics,
                warnings,
            )

        if len(lot_sizes) != 1:
            return LotValidationResult(
                False,
                "BLOCK",
                "MIXED_LOT_SIZE_STRUCTURE",
                f"Multi-leg structure has mixed lot sizes {sorted(lot_sizes)}; refusing execution.",
                resolved_mode,
                max(lots_per_leg or [0]),
                0,
                0,
                0,
                len(legs),
                sum(abs(int(getattr(l, "quantity", 0) or 0)) for l in legs),
                diagnostics,
                warnings,
            )

        if len(set(lots_per_leg)) != 1:
            return LotValidationResult(
                False,
                "BLOCK",
                "LEG_LOT_COUNT_MISMATCH",
                f"All spread legs must use the same lot count; found {lots_per_leg}.",
                resolved_mode,
                max(lots_per_leg or [0]),
                0,
                0,
                next(iter(lot_sizes)) if lot_sizes else 0,
                len(legs),
                sum(abs(int(getattr(l, "quantity", 0) or 0)) for l in legs),
                diagnostics,
                warnings,
            )

        approved_lots = lots_per_leg[0] if lots_per_leg else 0
        lot_size = next(iter(lot_sizes)) if lot_sizes else 0
        executable_qty = approved_lots * lot_size
        return LotValidationResult(
            True,
            "APPROVE",
            "LOT_SIZE_VALIDATED",
            "All leg quantities are broker lot-size compliant.",
            resolved_mode,
            approved_lots,
            approved_lots,
            executable_qty,
            lot_size,
            len(legs),
            sum(abs(int(getattr(l, "quantity", 0) or 0)) for l in legs),
            diagnostics,
            warnings,
        )

    def assert_plan_valid(self, plan: ExecutionPlan, *, mode: str | None = None) -> LotValidationResult:
        result = self.validate_plan(plan, mode=mode)
        if not result.approved:
            raise LotSizeSafetyError(f"{result.reason_code}: {result.reason_message}")
        return result

    @staticmethod
    def resize_plan_to_lots(plan: ExecutionPlan, lots: int, lot_size: int) -> ExecutionPlan:
        lots = int(lots or 0)
        lot_size = int(lot_size or 0)
        if lots <= 0 or lot_size <= 0:
            raise LotSizeSafetyError(f"Cannot resize to lots={lots}, lot_size={lot_size}")
        qty = lots * lot_size
        resized: list[OptionLeg] = []
        for leg in getattr(plan, "legs", []) or []:
            resized.append(OptionLeg(
                leg.instrument, leg.expiry, leg.strike, leg.option_type, leg.transaction,
                qty, leg.price, leg.delta, leg.gamma, leg.theta, leg.vega,
                leg.tradingsymbol, leg.exchange, leg.instrument_token, lot_size,
            ))
        return ExecutionPlan(plan.mode, plan.strategy_name, plan.instrument, resized, plan.order_type, plan.product, plan.entry, plan.risk_reward, list(plan.remarks), plan.exit_plan, plan.decision_id)

    @staticmethod
    def _mode(plan: ExecutionPlan, mode: str | None = None) -> str:
        raw = mode if mode is not None else getattr(plan, "mode", "PAPER")
        return str(getattr(raw, "value", raw) or "PAPER").upper()
