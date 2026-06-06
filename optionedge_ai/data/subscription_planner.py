from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from typing import Any, Iterable


class SubscriptionMode(str, Enum):
    FULL = "FULL"
    QUOTE = "QUOTE"
    LTP = "LTP"


@dataclass(frozen=True)
class SubscriptionCandidate:
    instrument_token: int
    tradingsymbol: str = ""
    underlying: str = ""
    expiry: str = ""
    strike: float | None = None
    atm_distance: int = 0
    selected_leg: bool = False
    required: bool = False

    @classmethod
    def from_mapping(cls, row: dict[str, Any] | Any) -> "SubscriptionCandidate":
        if not isinstance(row, dict):
            row = {"instrument_token": row}
        token = int(float(row.get("instrument_token") or row.get("token") or 0))
        return cls(
            instrument_token=token,
            tradingsymbol=str(row.get("tradingsymbol") or row.get("symbol") or ""),
            underlying=str(row.get("underlying") or row.get("instrument") or ""),
            expiry=str(row.get("expiry") or ""),
            strike=_float_or_none(row.get("strike")),
            atm_distance=abs(int(float(row.get("atm_distance") or row.get("distance_from_atm") or 0))),
            selected_leg=bool(row.get("selected_leg") or row.get("is_selected_leg") or row.get("selected")),
            required=bool(row.get("required") or row.get("mandatory")),
        )

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class SubscriptionPlan:
    full_tokens: tuple[int, ...] = field(default_factory=tuple)
    quote_tokens: tuple[int, ...] = field(default_factory=tuple)
    ltp_tokens: tuple[int, ...] = field(default_factory=tuple)
    rejected_tokens: tuple[int, ...] = field(default_factory=tuple)
    readiness_state: str = "UNKNOWN"
    reason_codes: tuple[str, ...] = field(default_factory=tuple)
    full_depth_overload_blocked: bool = False
    max_total_tokens: int = 3000
    max_full_depth_tokens: int = 200
    schema_version: str = "subscription_planner.v1"

    @property
    def subscribed_tokens(self) -> tuple[int, ...]:
        return tuple(dict.fromkeys((*self.full_tokens, *self.quote_tokens, *self.ltp_tokens)))

    def to_dict(self) -> dict[str, Any]:
        return {
            "full_tokens": list(self.full_tokens),
            "quote_tokens": list(self.quote_tokens),
            "ltp_tokens": list(self.ltp_tokens),
            "rejected_tokens": list(self.rejected_tokens),
            "subscribed_tokens": list(self.subscribed_tokens),
            "readiness_state": self.readiness_state,
            "reason_codes": list(self.reason_codes),
            "full_depth_overload_blocked": self.full_depth_overload_blocked,
            "max_total_tokens": self.max_total_tokens,
            "max_full_depth_tokens": self.max_full_depth_tokens,
            "schema_version": self.schema_version,
        }


class SubscriptionPlanner:
    """Build a bounded token subscription plan from prebuilt instrument metadata."""

    def __init__(
        self,
        *,
        max_total_tokens: int = 3000,
        max_full_depth_tokens: int = 200,
        max_full_depth_atm_distance: int = 8,
        far_token_mode: SubscriptionMode = SubscriptionMode.QUOTE,
    ) -> None:
        self.max_total_tokens = max(1, int(max_total_tokens or 3000))
        self.max_full_depth_tokens = max(1, int(max_full_depth_tokens or 200))
        self.max_full_depth_atm_distance = max(0, int(max_full_depth_atm_distance or 0))
        self.far_token_mode = far_token_mode if isinstance(far_token_mode, SubscriptionMode) else SubscriptionMode(str(far_token_mode or "QUOTE").upper())

    def build(self, candidates: Iterable[SubscriptionCandidate | dict[str, Any] | int]) -> SubscriptionPlan:
        normalized = [c if isinstance(c, SubscriptionCandidate) else SubscriptionCandidate.from_mapping(c) for c in candidates]
        normalized = [c for c in normalized if int(c.instrument_token or 0) > 0]
        deduped: dict[int, SubscriptionCandidate] = {}
        for candidate in normalized:
            existing = deduped.get(candidate.instrument_token)
            if existing is None or self._priority(candidate) < self._priority(existing):
                deduped[candidate.instrument_token] = candidate
        ordered = sorted(deduped.values(), key=self._priority)
        full: list[int] = []
        quote: list[int] = []
        ltp: list[int] = []
        rejected: list[int] = []
        reasons: list[str] = []
        for candidate in ordered:
            token = int(candidate.instrument_token)
            if len(full) + len(quote) + len(ltp) >= self.max_total_tokens:
                rejected.append(token)
                continue
            needs_full = candidate.selected_leg or candidate.required or candidate.atm_distance <= self.max_full_depth_atm_distance
            if needs_full and len(full) < self.max_full_depth_tokens:
                full.append(token)
                continue
            if needs_full:
                reasons.append("FULL_DEPTH_CAP_APPLIED")
            if self.far_token_mode == SubscriptionMode.LTP:
                ltp.append(token)
            else:
                quote.append(token)
        if rejected:
            reasons.append("TOTAL_SUBSCRIPTION_CAP_APPLIED")
        if len(full) >= self.max_full_depth_tokens and any(c.atm_distance > self.max_full_depth_atm_distance and c.instrument_token not in full for c in ordered):
            reasons.append("FAR_STRIKE_FULL_DEPTH_OVERLOAD_BLOCKED")
        readiness = "READY" if full or quote or ltp else "BLOCKED"
        if rejected:
            readiness = "DEGRADED"
        return SubscriptionPlan(
            full_tokens=tuple(dict.fromkeys(full)),
            quote_tokens=tuple(dict.fromkeys(quote)),
            ltp_tokens=tuple(dict.fromkeys(ltp)),
            rejected_tokens=tuple(dict.fromkeys(rejected)),
            readiness_state=readiness,
            reason_codes=tuple(dict.fromkeys(reasons or ["SUBSCRIPTION_PLAN_READY"])),
            full_depth_overload_blocked="FAR_STRIKE_FULL_DEPTH_OVERLOAD_BLOCKED" in reasons or "FULL_DEPTH_CAP_APPLIED" in reasons,
            max_total_tokens=self.max_total_tokens,
            max_full_depth_tokens=self.max_full_depth_tokens,
        )

    def build_from_universe(
        self,
        universe: Any,
        *,
        selected_tradingsymbols: Iterable[str] = (),
    ) -> SubscriptionPlan:
        """Build subscription modes from a prepared instrument-universe snapshot."""
        if universe is None:
            return SubscriptionPlan(
                readiness_state="BLOCKED",
                reason_codes=("INSTRUMENT_UNIVERSE_MISSING",),
                max_total_tokens=self.max_total_tokens,
                max_full_depth_tokens=self.max_full_depth_tokens,
            )
        if hasattr(universe, "subscription_candidates"):
            candidates = universe.subscription_candidates(selected_tradingsymbols=selected_tradingsymbols)
        elif isinstance(universe, dict):
            contracts = universe.get("contracts") or []
            candidates = [
                {
                    "instrument_token": c.get("instrument_token"),
                    "tradingsymbol": c.get("tradingsymbol", ""),
                    "underlying": universe.get("symbol") or c.get("underlying", ""),
                    "expiry": c.get("expiry", ""),
                    "strike": c.get("strike"),
                    "atm_distance": c.get("atm_distance", 0),
                    "selected_leg": c.get("selected_leg", False),
                    "required": c.get("required", False),
                }
                for c in contracts
                if isinstance(c, dict)
            ]
        else:
            candidates = []
        plan = self.build(candidates)
        universe_state = str(getattr(universe, "readiness_state", "") or (universe.get("readiness_state", "") if isinstance(universe, dict) else ""))
        universe_reasons = tuple(getattr(universe, "reason_codes", ()) or (universe.get("reason_codes", ()) if isinstance(universe, dict) else ()))
        if universe_state in {"HALTED", "PRESTART", "WARMING"} and not plan.subscribed_tokens:
            return SubscriptionPlan(
                readiness_state="BLOCKED",
                reason_codes=tuple(dict.fromkeys((*universe_reasons, "INSTRUMENT_UNIVERSE_NOT_READY"))),
                max_total_tokens=self.max_total_tokens,
                max_full_depth_tokens=self.max_full_depth_tokens,
            )
        if universe_state == "DEGRADED" and plan.readiness_state == "READY":
            return SubscriptionPlan(
                full_tokens=plan.full_tokens,
                quote_tokens=plan.quote_tokens,
                ltp_tokens=plan.ltp_tokens,
                rejected_tokens=plan.rejected_tokens,
                readiness_state="DEGRADED",
                reason_codes=tuple(dict.fromkeys((*universe_reasons, *plan.reason_codes))),
                full_depth_overload_blocked=plan.full_depth_overload_blocked,
                max_total_tokens=plan.max_total_tokens,
                max_full_depth_tokens=plan.max_full_depth_tokens,
            )
        return plan

    def _priority(self, candidate: SubscriptionCandidate) -> tuple[int, int, int]:
        selected = 0 if candidate.selected_leg else 1
        required = 0 if candidate.required else 1
        return (selected, required, abs(int(candidate.atm_distance or 0)))


def _float_or_none(value: Any) -> float | None:
    try:
        if value in (None, "", "None", "null"):
            return None
        return float(value)
    except Exception:
        return None
