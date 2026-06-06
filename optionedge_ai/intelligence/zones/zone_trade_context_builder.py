from __future__ import annotations

from typing import Any

from .zone_models import ZoneConfig, SupplyDemandZone


class ZoneTradeContextBuilder:
    """Builds target, invalidation and RR context from real detected zones."""

    def __init__(self, config: ZoneConfig | None = None) -> None:
        self.config = config or ZoneConfig()

    def build(self, *, current_price: float, nearest_demand: SupplyDemandZone | None, nearest_supply: SupplyDemandZone | None, selected: SupplyDemandZone | None) -> dict[str, Any]:
        if not selected:
            return {
                "zone_target": None,
                "zone_invalidation": None,
                "zone_rr": None,
                "poor_rr_warning": "No actionable zone context",
                "entry_quality_impact": "WAIT",
                "target_quality_impact": "UNKNOWN",
                "stop_invalidation_reference": None,
            }
        target = nearest_supply.lower if selected.zone_type == "DEMAND" and nearest_supply else nearest_demand.upper if nearest_demand else selected.target
        invalidation = selected.invalidation
        rr = None
        if target is not None and invalidation is not None:
            rr = round(abs(float(target) - current_price) / max(0.01, abs(current_price - float(invalidation))), 2)
        poor = rr is None or rr < self.config.min_rr_to_opposite_zone
        return {
            "nearest_demand_zone": nearest_demand.to_dict() if nearest_demand else None,
            "nearest_supply_zone": nearest_supply.to_dict() if nearest_supply else None,
            "zone_target": target,
            "zone_invalidation": invalidation,
            "zone_rr": rr,
            "poor_rr_warning": "Zone RR below configured minimum" if poor else "",
            "entry_quality_impact": "REDUCE" if poor else "BOOST_OR_ALLOW",
            "target_quality_impact": "POOR" if poor else "GOOD",
            "stop_invalidation_reference": invalidation,
        }
