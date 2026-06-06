from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable, List, Tuple

from optionedge_ai.contracts.enums import TransactionType
from optionedge_ai.contracts.models import OptionLeg, StrikeSelectionResult


@dataclass(frozen=True)
class SpreadLegValidationResult:
    approved: bool
    status: str
    severity: str
    reasons: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)

    @property
    def primary_reason(self) -> str:
        return (self.reasons or self.warnings or ["SPREAD_LEG_VALIDATION_OK"])[0]


class SpreadLegValidator:
    """Institutional spread-leg integrity guard used before POP/EV and execution.

    This is intentionally strategy-agnostic and mode-agnostic. PAPER and LIVE both
    receive the same hard validation so a malformed structure cannot be analysed,
    paper-traded, or routed live. It protects against duplicate same-leg pairs such
    as BUY and SELL of the exact same tradingsymbol/strike/expiry/option type.
    """

    def validate(self, strike: StrikeSelectionResult | None) -> SpreadLegValidationResult:
        if strike is None:
            return SpreadLegValidationResult(False, "NO_STRIKE_SELECTION", "FATAL", ["NO_STRIKE_SELECTION"], diagnostics={})
        return self.validate_legs(strike.legs, strategy_name=strike.strategy_name)

    def validate_legs(self, legs: Iterable[OptionLeg] | None, *, strategy_name: str = "") -> SpreadLegValidationResult:
        legs = list(legs or [])
        if not legs:
            return SpreadLegValidationResult(False, "NO_LEGS", "FATAL", ["NO_LEGS"], diagnostics={"strategy": strategy_name})

        reasons: list[str] = []
        warnings: list[str] = []
        diagnostics: dict[str, Any] = {"strategy": strategy_name, "leg_count": len(legs), "leg_keys": []}

        signed_by_contract: dict[Tuple[Any, ...], set[str]] = {}
        qty_by_contract: dict[Tuple[Any, ...], dict[str, int]] = {}
        symbol_seen: dict[str, int] = {}

        for idx, leg in enumerate(legs):
            key = self._contract_key(leg)
            diagnostics["leg_keys"].append({"index": idx, "key": key, "transaction": self._tx(leg), "qty": int(getattr(leg, "quantity", 0) or 0), "price": getattr(leg, "price", None)})
            signed_by_contract.setdefault(key, set()).add(self._tx(leg))
            qty_by_contract.setdefault(key, {"BUY": 0, "SELL": 0})[self._tx(leg)] += abs(int(getattr(leg, "quantity", 0) or 0))
            if getattr(leg, "tradingsymbol", None):
                symbol_seen[str(leg.tradingsymbol)] = symbol_seen.get(str(leg.tradingsymbol), 0) + 1
            if int(getattr(leg, "quantity", 0) or 0) <= 0:
                reasons.append("INVALID_LEG_QUANTITY")
            if getattr(leg, "price", None) is not None and float(getattr(leg, "price") or 0.0) < 0:
                reasons.append("INVALID_NEGATIVE_LEG_PRICE")

        opposite_same_contract = []
        for key, sides in signed_by_contract.items():
            if "BUY" in sides and "SELL" in sides:
                qtys = qty_by_contract.get(key, {})
                opposite_same_contract.append({"key": key, "buy_qty": qtys.get("BUY", 0), "sell_qty": qtys.get("SELL", 0)})

        if opposite_same_contract:
            # Buying and selling the exact same option contract in one strategy is usually a construction bug.
            # It creates a false spread and can hide risk/EV. Block before RR/POP.
            reasons.append("DUPLICATE_OPPOSITE_SAME_CONTRACT_LEGS")
            diagnostics["opposite_same_contract"] = opposite_same_contract

        duplicate_symbols = {s: c for s, c in symbol_seen.items() if c > 1}
        if duplicate_symbols:
            warnings.append("DUPLICATE_TRADINGSYMBOL_REFERENCED")
            diagnostics["duplicate_tradingsymbols"] = duplicate_symbols

        if len(legs) >= 2:
            unique_contracts = set(signed_by_contract)
            if len(unique_contracts) == 1:
                reasons.append("ALL_LEGS_COLLAPSE_TO_ONE_CONTRACT")

        approved = not reasons
        return SpreadLegValidationResult(
            approved=approved,
            status="APPROVED" if approved else "BLOCKED",
            severity="INFO" if approved else "FATAL",
            reasons=sorted(set(reasons)),
            warnings=sorted(set(warnings)),
            diagnostics=diagnostics,
        )

    def _tx(self, leg: OptionLeg) -> str:
        tx = getattr(leg, "transaction", "")
        if isinstance(tx, TransactionType):
            return tx.value.upper()
        return str(tx or "").upper()

    def _contract_key(self, leg: OptionLeg) -> Tuple[Any, ...]:
        symbol = str(getattr(leg, "tradingsymbol", "") or "").strip().upper()
        if symbol:
            return ("SYMBOL", str(getattr(leg, "exchange", "NFO") or "NFO").upper(), symbol)
        opt_type = getattr(getattr(leg, "option_type", None), "value", getattr(leg, "option_type", ""))
        return (
            "CONTRACT",
            str(getattr(leg, "instrument", "") or "").upper(),
            str(getattr(leg, "expiry", "") or "")[:10],
            float(getattr(leg, "strike", 0.0) or 0.0),
            str(opt_type or "").upper(),
        )
