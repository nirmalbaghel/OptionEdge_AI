from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from ._utils import sf, to_dict, upper


@dataclass
class OpenTradeAdverseContextResult:
    adverse_context_status: str = "LOW"
    adverse_zone_oi_context: str = "NONE"
    adverse_intraday_context: str = "NONE"
    failed_breakout_against_position: str = "NO"
    volume_climax_against_position: str = "NO"
    exit_tightening_action: str = "NONE"
    exit_escalation_reason: str = ""
    decision_impact: str = "NEUTRAL"
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class OpenTradeAdverseContextEngine:
    """Combines Patch 1 and Patch 2 context for open-position exit tightening."""

    def evaluate(self, *, position: Any = None, zone: Any = None, oi_flow: Any = None, intraday: Any = None, order_flow: Any = None, trap: Any = None) -> OpenTradeAdverseContextResult:
        p = to_dict(position); z = to_dict(zone); o = to_dict(oi_flow); c = to_dict(intraday); of = to_dict(order_flow); tr = to_dict(trap)
        side = upper(p.get("direction") or p.get("position_direction") or p.get("side") or p.get("bias"), "UNKNOWN")
        strategy = upper(p.get("strategy") or p.get("strategy_name"), "UNKNOWN")
        bullish_pos = side in {"BULLISH", "LONG", "CE", "CALL"} or "BULL" in strategy or "CALL" in strategy
        bearish_pos = side in {"BEARISH", "SHORT", "PE", "PUT"} or "BEAR" in strategy or "PUT" in strategy
        reasons: list[str] = []
        zone_ctx = "NONE"; intra_ctx = "NONE"; failed_against = "NO"; climax_against = "NO"; score = 0.0
        if bullish_pos:
            if upper(z.get("price_location")) == "AT_SUPPLY" and sf(o.get("call_writing_strength"), 0) >= 55:
                zone_ctx = "BULLISH_POSITION_AT_SUPPLY_WITH_CALL_WRITING"; score += 32; reasons.append("Bullish position reached supply with call writing pressure")
            if upper(tr.get("fake_breakout_status")) in {"FAKE_BREAKOUT", "FAILED_BREAKOUT", "YES"} or upper(tr.get("failed_orb_status")) in {"FAILED_ORB", "FAILED_BREAKOUT", "YES"}:
                failed_against = "YES"; score += 28; reasons.append("Failed breakout/fakeout is against bullish position")
        if bearish_pos:
            if upper(z.get("price_location")) == "AT_DEMAND" and sf(o.get("put_writing_strength"), 0) >= 55:
                zone_ctx = "BEARISH_POSITION_AT_DEMAND_WITH_PUT_WRITING"; score += 32; reasons.append("Bearish position reached demand with put writing pressure")
            if upper(tr.get("fake_breakdown_status")) in {"FAKE_BREAKDOWN", "FAILED_BREAKDOWN", "YES"} or upper(tr.get("failed_orb_status")) in {"FAILED_ORB", "FAILED_BREAKDOWN", "YES"}:
                failed_against = "YES"; score += 28; reasons.append("Failed breakdown/fakeout is against bearish position")
        if upper(of.get("volume_climax_status")) in {"CLIMAX", "BUYING_CLIMAX", "SELLING_CLIMAX", "EXHAUSTION"}:
            climax_against = "YES"; score += 18; reasons.append("Volume climax/exhaustion requires open-trade exit tightening")
        if upper(c.get("intraday_context_decision_impact")) in {"WAIT", "WAIT_OR_REDUCE", "REDUCE", "BLOCK"}:
            intra_ctx = upper(c.get("intraday_context_decision_impact")); score += 10
        if score >= 50:
            status = "HIGH"; action = "EXIT_TIGHTEN_OR_PARTIAL"; impact = "EXIT_ESCALATE"
        elif score >= 25:
            status = "ADVERSE"; action = "TIGHTEN_STOP"; impact = "WAIT"
        else:
            status = "LOW"; action = "NONE"; impact = "NEUTRAL"
        return OpenTradeAdverseContextResult(status, zone_ctx, intra_ctx, failed_against, climax_against, action, "; ".join(reasons), impact, [])
