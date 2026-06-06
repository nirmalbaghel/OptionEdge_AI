from __future__ import annotations
from optionedge_ai.contracts.enums import StrategyFamily
class ChartDecisionFilter:
    def compatibility(self, strategy_profile, chart_snapshot) -> tuple[bool, list[str], float]:
        reasons=[]; penalty=0.0
        if not chart_snapshot or not chart_snapshot.approved:
            return True, ['Chart layer unavailable/neutral; not blocking non-chart strategies'], 0.0
        d=chart_snapshot.final_direction
        family=strategy_profile.family.value if hasattr(strategy_profile.family,'value') else str(strategy_profile.family)
        if family=='DIRECTIONAL_SPREADS':
            reasons.append(f'Directional strategy uses chart direction {d}')
            return d in {'BULLISH','BEARISH'}, reasons, 0.0
        if family=='VOLATILITY_BUYING' and chart_snapshot.breakout_score>=55:
            reasons.append('Breakout chart context supports long-vol strategy')
            return True, reasons, 4.0
        if family=='VOLATILITY_SELLING' and chart_snapshot.breakout_score>=70:
            reasons.append('Strong breakout chart context penalizes premium selling')
            return True, reasons, -8.0
        return True, reasons or ['Chart context compatible'], penalty
