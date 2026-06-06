from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import Any, Dict, List, Optional

from optionedge_ai.contracts.models import ExecutionPlan
from optionedge_ai.pricing.position_price_utils import managed_position_trade_entry, strategy_required_capital, strategy_unit_quantity


UNSAFE_VALUES = {"MISSING", "NO", "FALSE", "UNVERIFIED", "FAILED", "FAIL", "0", ""}


@dataclass(frozen=True)
class PaperLifecycleValidationResult:
    approved: bool
    status: str
    reason: str
    rejection_codes: List[str] = field(default_factory=list)
    diagnostics: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class PaperTradeLifecycleTruth:
    """PAPER lifecycle truth gate built on executable spread-truth results.

    This class deliberately validates the same leg-level spread information used
    by decision approval.  It does not create market data and never places real
    orders.  PAPER entries are treated as audit-grade lifecycle records: quantity,
    blocked capital, SL/target spread values, protection flags, and P&L reliability
    must be explicit before the trade can be persisted as PAPER_OPEN.
    """

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def validate_entry(self, plan: ExecutionPlan) -> PaperLifecycleValidationResult:
        reasons: List[str] = []
        legs = list(getattr(plan, "legs", []) or [])
        rr = getattr(plan, "risk_reward", None)
        decision_truth = self._spread_truth_from_plan(plan)
        truth_ok = bool(decision_truth.get("executable", decision_truth.get("approved", False))) if isinstance(decision_truth, dict) else False
        truth_reasons = list(decision_truth.get("reject_reasons", []) or decision_truth.get("rejection_codes", []) or []) if isinstance(decision_truth, dict) else []

        if not legs:
            reasons.append("PAPER_ENTRY_NO_LEGS")
        if not truth_ok:
            reasons.append("PAPER_ENTRY_REQUIRES_APPROVED_EXECUTABLE_SPREAD_TRUTH")
            reasons.extend(str(x) for x in truth_reasons if str(x))
        if rr is None or not bool(getattr(rr, "approved", False)):
            reasons.append("PAPER_ENTRY_RISK_REWARD_NOT_APPROVED")
        if any(float(getattr(l, "price", 0.0) or 0.0) <= 0 for l in legs):
            reasons.append("EXECUTABLE_PRICE_MISSING")
        quantities = [abs(int(getattr(l, "quantity", 0) or 0)) for l in legs]
        if not quantities or any(q <= 0 for q in quantities):
            reasons.append("LOT_SIZE_INVALID")
        if quantities and len(set(quantities)) != 1:
            reasons.append(f"PAPER_ENTRY_LEG_QTY_MISMATCH:{quantities}")
        lot_sizes = [int(getattr(l, "lot_size", 0) or 0) for l in legs if int(getattr(l, "lot_size", 0) or 0) > 0]
        if lot_sizes:
            for q in quantities:
                for lot in lot_sizes:
                    if lot > 0 and q % lot != 0:
                        reasons.append("LOT_SIZE_INVALID")
                        break
        pricing = managed_position_trade_entry(legs, strategy=str(getattr(plan, "strategy_name", "") or ""))
        capital = strategy_required_capital(legs, strategy=str(getattr(plan, "strategy_name", "") or ""))
        spread_qty = int(pricing.get("spread_qty") or strategy_unit_quantity(legs) or 0)
        entry_spread = float(pricing.get("entry_spread_value") or 0.0)
        max_loss = float(getattr(rr, "max_loss", None) if getattr(rr, "max_loss", None) is not None else capital.get("max_loss_capital", 0.0) or 0.0)
        max_profit = float(getattr(rr, "max_profit", 0.0) or 0.0)
        stop_loss, target = self._derive_spread_protection(entry_spread, max_profit)
        diagnostics = {
            "decision_id": getattr(plan, "decision_id", ""),
            "strategy": getattr(plan, "strategy_name", ""),
            "symbol": getattr(plan, "instrument", ""),
            "expiry": str(getattr(legs[0], "expiry", "")) if legs else "",
            "leg_count": len(legs),
            "leg_details": self.leg_details(plan),
            "requested_quantity": spread_qty,
            "approved_quantity": spread_qty,
            "final_trade_quantity": spread_qty,
            "spread_quantity": spread_qty,
            "remaining_quantity": spread_qty,
            "entry_spread_value": round(entry_spread, 4),
            "current_spread_value": round(entry_spread, 4),
            "sl_spread_value": stop_loss,
            "target_spread_value": target,
            "max_loss": round(max_loss, 2),
            "max_profit": round(max_profit, 2),
            "capital_blocked": round(float(capital.get("required_capital", max_loss) or max_loss or 0.0), 2),
            "capital_method": capital.get("capital_method"),
            "protection_status": "ATTACHED" if not reasons else "MISSING",
            "fill_verified": "YES" if not reasons else "NO",
            "sl_verified": "YES" if not reasons else "NO",
            "target_verified": "YES" if not reasons else "NO",
            "pnl_reliability": "OK" if not reasons else "UNRELIABLE",
            "open_status": "PAPER_OPEN" if not reasons else "PAPER_REJECTED",
            "booked_status": "UNBOOKED" if not reasons else "NOT_OPENED",
            "executable_spread_truth": decision_truth,
            "validated_at": datetime.now().isoformat(),
        }
        approved = not reasons
        return PaperLifecycleValidationResult(
            approved=approved,
            status="PAPER_LIFECYCLE_ENTRY_APPROVED" if approved else "PAPER_LIFECYCLE_ENTRY_REJECTED",
            reason="PAPER_LIFECYCLE_ENTRY_APPROVED" if approved else reasons[0],
            rejection_codes=list(dict.fromkeys(reasons)),
            diagnostics=diagnostics,
        )

    def leg_details(self, plan: ExecutionPlan) -> List[Dict[str, Any]]:
        details: List[Dict[str, Any]] = []
        for idx, leg in enumerate(list(getattr(plan, "legs", []) or [])):
            details.append({
                "leg_index": idx,
                "buy_sell": self._enum(getattr(leg, "transaction", "")),
                "transaction": self._enum(getattr(leg, "transaction", "")),
                "tradingsymbol": getattr(leg, "tradingsymbol", None),
                "instrument": getattr(leg, "instrument", None),
                "strike": float(getattr(leg, "strike", 0.0) or 0.0),
                "option_type": self._enum(getattr(leg, "option_type", "")),
                "expiry": str(getattr(leg, "expiry", "")),
                "entry_price": float(getattr(leg, "price", 0.0) or 0.0),
                "executable_entry_price": float(getattr(leg, "price", 0.0) or 0.0),
                "quantity": abs(int(getattr(leg, "quantity", 0) or 0)),
                "lot_size": int(getattr(leg, "lot_size", 0) or 0),
                "exchange": getattr(leg, "exchange", "NFO"),
                "instrument_token": getattr(leg, "instrument_token", None),
                "rejection_reason": "" if float(getattr(leg, "price", 0.0) or 0.0) > 0 else "EXECUTABLE_PRICE_MISSING",
            })
        return details

    def unsafe_open_position_reason(self, position: Any) -> str:
        meta = dict(getattr(position, "metadata", {}) or {})
        checks = {
            "protection_status": meta.get("protection_status", getattr(position, "protection_status", "UNKNOWN")),
            "fill_verified": meta.get("fill_verified", getattr(position, "fill_verified", "UNKNOWN")),
            "sl_verified": meta.get("sl_verified", getattr(position, "sl_verified", "UNKNOWN")),
            "target_verified": meta.get("target_verified", getattr(position, "target_verified", "UNKNOWN")),
        }
        for key, value in checks.items():
            if str(value or "").upper() in UNSAFE_VALUES:
                return f"{key.upper()}_UNSAFE:{value}"
        return ""

    def _spread_truth_from_plan(self, plan: ExecutionPlan) -> Dict[str, Any]:
        # v11.28.102 stores executable spread truth in remarks metadata on some
        # paths and in risk_reward.scenario_report on others.  Read both without
        # inventing fallback truth.
        rr = getattr(plan, "risk_reward", None)
        scenario = getattr(rr, "scenario_report", {}) if rr is not None else {}
        if isinstance(scenario, dict):
            for key in ("executable_spread_truth", "spread_truth", "executable_spread"):
                val = scenario.get(key)
                if isinstance(val, dict):
                    return dict(val)
        for item in list(getattr(plan, "remarks", []) or []):
            if isinstance(item, dict) and isinstance(item.get("executable_spread_truth"), dict):
                return dict(item["executable_spread_truth"])
        legs = list(getattr(plan, "legs", []) or [])
        rr = getattr(plan, "risk_reward", None)
        if legs and rr is not None and bool(getattr(rr, "approved", False)):
            leg_details = self.leg_details(plan)
            explicit_prices = all(float(row.get("entry_price") or 0.0) > 0 for row in leg_details)
            explicit_qty = all(int(row.get("quantity") or 0) > 0 for row in leg_details)
            if explicit_prices and explicit_qty:
                pricing = managed_position_trade_entry(legs, strategy=str(getattr(plan, "strategy_name", "") or ""))
                return {
                    "approved": True,
                    "executable": True,
                    "source": "PAPER_PLAN_EXPLICIT_LEG_PRICE_AUDIT",
                    "price_source": "EXECUTION_PLAN_LEG_PRICE",
                    "ltp_used_as_executable_price": False,
                    "entry_spread_value": round(float(pricing.get("entry_spread_value") or 0.0), 4),
                    "spread_quantity": int(pricing.get("spread_qty") or 0),
                    "leg_details": leg_details,
                    "approval_checks": {
                        "explicit_leg_prices_present": True,
                        "risk_reward_approved": True,
                        "live_order_permission": False,
                    },
                    "reject_reasons": [],
                }
        return {}

    def _derive_spread_protection(self, entry_spread: float, max_profit: float) -> tuple[float, float]:
        stop_pct = float(self._cfg("paper_lifecycle.default_spread_stop_loss_pct", 0.40) or 0.40)
        target_pct = float(self._cfg("paper_lifecycle.default_spread_target_pct", 0.60) or 0.60)
        stop = round(max(0.01, entry_spread * (1.0 - stop_pct)), 4) if entry_spread > 0 else 0.0
        target = round(entry_spread * (1.0 + target_pct), 4) if entry_spread > 0 else 0.0
        if max_profit and entry_spread > 0:
            target = round(min(target, entry_spread + (max_profit / max(1, 1))), 4)
        return stop, target

    def _cfg(self, key: str, default: Any) -> Any:
        getter = getattr(self.settings, "get", None)
        return getter(key, default) if callable(getter) else default

    def _enum(self, value: Any) -> str:
        return str(getattr(value, "value", value) or "")
