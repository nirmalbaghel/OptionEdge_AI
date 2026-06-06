from __future__ import annotations

from typing import Any, List
from optionedge_ai.contracts.models import PortfolioRiskSnapshot, OptionLeg
from .portfolio_greeks_command_center import PortfolioGreeksCommandCenter


class PortfolioRiskMonitor:
    """Portfolio-level risk gate for proposed PAPER/LIVE trades.

    The monitor preserves the existing decision flow but upgrades single-trade
    risk into desk-style portfolio exposure governance: aggregate Greeks, heat,
    same-expiry concentration, correlated index exposure, gap/vol-shock stress,
    and broker truth awareness. PAPER and LIVE call the same logic; LIVE fails
    closed when broker portfolio truth is unreadable.
    """

    def __init__(self, broker: Any | None = None, settings: Any | None = None) -> None:
        self.broker = broker
        self.settings = settings
        self.command_center = PortfolioGreeksCommandCenter(settings, broker)
        self.last_decision = None

    def _get(self, path: str, default=None):
        try:
            return self.settings.get(path, default) if self.settings is not None else default
        except Exception:
            return default

    def snapshot(self, planned_legs: List[OptionLeg] | None = None, instrument: str = "", strategy: str = "") -> PortfolioRiskSnapshot:
        planned_legs = planned_legs or []
        mode = str(self._get("execution.mode", self._get("app.mode", "PAPER")) or "PAPER").upper()
        decision = self.command_center.evaluate(planned_legs, instrument=instrument, strategy=strategy, mode=mode)
        self.last_decision = decision
        snap = PortfolioRiskSnapshot(
            net_delta=decision.net_delta,
            net_gamma=decision.net_gamma,
            net_theta=decision.net_theta,
            net_vega=decision.net_vega,
            margin_used=decision.capital_used,
            margin_available=decision.capital_available,
            open_positions=decision.open_positions,
            daily_pnl=decision.daily_pnl,
            approved=decision.approved,
            reasons=decision.reasons + decision.warnings,
        )
        # Existing serializers use dataclass fields, so important dashboard fields
        # are added to the dataclass in contracts.models. Runtime attributes below
        # are still useful for direct code consumers.
        for k, v in decision.to_dict().items():
            try:
                setattr(snap, k, v)
            except Exception:
                pass
        return snap
