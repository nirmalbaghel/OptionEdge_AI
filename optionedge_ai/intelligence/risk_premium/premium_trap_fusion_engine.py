from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import clamp, first, sf, to_dict, upper


@dataclass
class PremiumTrapResult:
    premium_trap_status: str = "UNKNOWN"
    premium_expensive_status: str = "UNKNOWN"
    theta_decay_risk: str = "UNKNOWN"
    iv_crush_risk: str = "UNKNOWN"
    liquidity_premium_risk: str = "UNKNOWN"
    zone_distance_risk: str = "UNKNOWN"
    rr_to_next_zone_risk: str = "UNKNOWN"
    premium_decision_impact: str = "NEUTRAL"
    premium_trap_explanation: list[str] = field(default_factory=list)
    confidence: float = 0.0
    data_quality: str = "UNKNOWN"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class PremiumTrapFusionEngine:
    """Fuses premium quality with Patch 1 zone/OI and Patch 2 context/trap signals.

    This engine does not fetch quotes or Greeks. It only consumes already-published
    truth fields and marks missing premium/IV/liquidity data as insufficient.
    """

    def __init__(
        self,
        *,
        min_rr_to_next_zone: float = 1.15,
        max_premium_to_expected_move_ratio: float = 0.45,
        max_bid_ask_spread_pct: float = 5.0,
        min_liquidity_score: float = 55.0,
        high_theta_decay_threshold: float = 70.0,
        iv_crush_warning_threshold: float = 65.0,
        premium_trap_block_threshold: float = 76.0,
        premium_trap_wait_threshold: float = 54.0,
    ) -> None:
        self.min_rr_to_next_zone = float(min_rr_to_next_zone)
        self.max_premium_to_expected_move_ratio = float(max_premium_to_expected_move_ratio)
        self.max_bid_ask_spread_pct = float(max_bid_ask_spread_pct)
        self.min_liquidity_score = float(min_liquidity_score)
        self.high_theta_decay_threshold = float(high_theta_decay_threshold)
        self.iv_crush_warning_threshold = float(iv_crush_warning_threshold)
        self.block_threshold = float(premium_trap_block_threshold)
        self.wait_threshold = float(premium_trap_wait_threshold)

    def evaluate(self, *, premium: Any = None, zone: Any = None, order_flow: Any = None, trap: Any = None, context: Any = None, strategy_name: str | None = None) -> PremiumTrapResult:
        p = to_dict(premium); z = to_dict(zone); of = to_dict(order_flow); tr = to_dict(trap); c = to_dict(context)
        warnings: list[str] = []
        reasons: list[str] = []
        risk = 0.0
        missing: list[str] = []
        premium_paid = sf(first(p, names=("premium", "selected_premium", "entry_premium", "net_debit", "spread_debit", "current_premium")), -1)
        expected_move = sf(first(p, names=("expected_move", "movement_potential", "expected_underlying_move", "target_move")), -1)
        bid_ask_spread_pct = sf(first(p, names=("bid_ask_spread_pct", "spread_pct", "option_spread_pct")), -1)
        liquidity_score = sf(first(p, names=("liquidity_score", "option_liquidity_score")), -1)
        theta_risk_score = sf(first(p, names=("theta_decay_score", "theta_risk_score", "theta_decay_risk_score")), -1)
        iv_crush_score = sf(first(p, names=("iv_crush_score", "iv_crush_risk_score", "iv_rank", "iv_percentile")), -1)
        theta_label = upper(first(p, names=("theta_decay_risk", "premium_decay_risk", "theta_risk_status"), default=""), "UNKNOWN")
        iv_label = upper(first(p, names=("iv_crush_risk", "iv_crush_status", "iv_status"), default=""), "UNKNOWN")
        rr = sf(first(z, names=("zone_rr", "rr_to_next_zone")), -1)
        price_location = upper(first(z, names=("price_location",), default=""), "UNKNOWN")
        zone_strength = sf(first(z, names=("zone_strength",), default=0), 0)
        strategy = (strategy_name or upper(first(p, names=("strategy", "strategy_name"), default=""))).lower()
        option_buying = any(x in strategy for x in ("debit", "long", "bull_call", "bear_put", "call", "put")) and not any(x in strategy for x in ("credit", "short", "condor"))

        for name, value in [("premium", premium_paid), ("expected_move", expected_move), ("bid_ask_spread_pct", bid_ask_spread_pct), ("liquidity_score", liquidity_score)]:
            if value < 0:
                missing.append(name)
        if not p:
            return PremiumTrapResult(
                premium_trap_status="INSUFFICIENT_DATA",
                premium_expensive_status="UNKNOWN",
                theta_decay_risk="UNKNOWN",
                iv_crush_risk="UNKNOWN",
                liquidity_premium_risk="UNKNOWN",
                zone_distance_risk="UNKNOWN",
                rr_to_next_zone_risk="UNKNOWN",
                premium_decision_impact="WAIT",
                premium_trap_explanation=["Premium/IV/liquidity truth is missing; premium trap cannot be faked"],
                confidence=0.0,
                data_quality="INSUFFICIENT",
                warnings=["MISSING_PREMIUM_TRUTH"],
            )
        ratio = premium_paid / expected_move if premium_paid >= 0 and expected_move > 0 else None
        expensive = "UNKNOWN"
        if ratio is not None:
            if ratio > self.max_premium_to_expected_move_ratio:
                expensive = "EXPENSIVE_VS_MOVE"; risk += 24; reasons.append("Premium is expensive versus expected movement potential")
            elif ratio > self.max_premium_to_expected_move_ratio * 0.75:
                expensive = "MODERATE"; risk += 10; warnings.append("Premium-to-move ratio is moderate")
            else:
                expensive = "ACCEPTABLE"
        elif "premium" not in missing:
            missing.append("expected_move")
        theta_state = theta_label
        if theta_risk_score >= self.high_theta_decay_threshold or theta_label in {"HIGH", "EXTREME", "SAME_DAY_THETA_DOMINANCE"}:
            theta_state = "HIGH"; risk += 22; reasons.append("Theta/premium decay risk is high")
        elif theta_risk_score >= self.high_theta_decay_threshold * 0.75:
            theta_state = "MEDIUM"; risk += 8
        iv_state = iv_label
        if iv_crush_score >= self.iv_crush_warning_threshold or iv_label in {"HIGH", "EXTREME", "IV_CRUSH", "CRUSH"}:
            iv_state = "HIGH"; risk += 14; reasons.append("IV crush/expensive-IV risk is elevated")
        elif iv_crush_score >= self.iv_crush_warning_threshold * 0.75:
            iv_state = "MEDIUM"; risk += 6
        liq_state = "UNKNOWN"
        if bid_ask_spread_pct >= 0 and bid_ask_spread_pct > self.max_bid_ask_spread_pct:
            liq_state = "WIDE_SPREAD"; risk += 20; reasons.append("Bid/ask spread is too wide for premium quality")
        if liquidity_score >= 0:
            if liquidity_score < self.min_liquidity_score:
                liq_state = "WEAK_LIQUIDITY" if liq_state == "UNKNOWN" else liq_state + "+WEAK_LIQUIDITY"
                risk += 18; reasons.append("Option liquidity score is weak")
            elif liq_state == "UNKNOWN":
                liq_state = "ACCEPTABLE"
        zone_dist = "UNKNOWN"
        if price_location in {"AT_SUPPLY", "AT_DEMAND"} and zone_strength >= 55:
            zone_dist = "NEAR_STRONG_ZONE"; risk += 10; warnings.append("Premium entry is near a strong zone; movement room must be verified")
        elif price_location != "UNKNOWN":
            zone_dist = price_location
        rr_state = "UNKNOWN"
        if rr >= 0:
            if rr < self.min_rr_to_next_zone:
                rr_state = "POOR_RR_TO_NEXT_ZONE"; risk += 24; reasons.append("RR to next zone is poor for premium entry")
            elif rr < self.min_rr_to_next_zone * 1.3:
                rr_state = "MODERATE"; risk += 8
            else:
                rr_state = "ACCEPTABLE"
        if upper(of.get("volume_climax_status")) in {"CLIMAX", "EXHAUSTION", "BUYING_CLIMAX", "SELLING_CLIMAX"}:
            risk += 12; reasons.append("Volume climax increases premium chase risk")
        if upper(tr.get("trap_decision_impact")) in {"BLOCK", "WAIT", "REDUCE"}:
            risk += 16; reasons.append("Trap/fakeout context increases premium trap risk")
        if option_buying and upper(c.get("day_type")) in {"MEAN_REVERSION_DAY_CANDIDATE", "RANGE_DAY"}:
            risk += 8; warnings.append("Option buying on mean-reversion/range context needs stronger move proof")
        if missing:
            warnings.append("Missing premium truth fields: " + ", ".join(sorted(set(missing))))
            risk += min(18, 4 * len(set(missing)))
        risk = clamp(risk)
        if risk >= self.block_threshold:
            status = "PREMIUM_TRAP_BLOCK"; impact = "BLOCK"
        elif risk >= self.wait_threshold:
            status = "PREMIUM_TRAP_WAIT"; impact = "WAIT"
        elif risk >= 35:
            status = "PREMIUM_TRAP_REDUCE"; impact = "REDUCE"
        else:
            status = "ACCEPTABLE"; impact = "NEUTRAL"
        dq = "PARTIAL" if missing else "OK"
        return PremiumTrapResult(
            premium_trap_status=status,
            premium_expensive_status=expensive,
            theta_decay_risk=theta_state,
            iv_crush_risk=iv_state,
            liquidity_premium_risk=liq_state,
            zone_distance_risk=zone_dist,
            rr_to_next_zone_risk=rr_state,
            premium_decision_impact=impact,
            premium_trap_explanation=reasons or ["Premium trap fusion accepted with available truth inputs"],
            confidence=round(100.0 - risk, 2),
            data_quality=dq,
            warnings=warnings,
        )
