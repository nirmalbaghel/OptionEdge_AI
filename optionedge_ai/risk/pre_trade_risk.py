from __future__ import annotations
from typing import Tuple, List
from optionedge_ai.contracts.models import StrikeSelectionResult, RiskRewardResult, OptionChainSnapshot, NewsEventSnapshot, PortfolioRiskSnapshot


class PreTradeRiskChecker:
    """Hard pre-trade risk gate for options strategies."""

    def __init__(
        self,
        max_spread_pct: float,
        min_liquidity_score: float,
        reject_below_rr: float,
        max_abs_delta: float = 500.0,
        max_abs_gamma: float = 5.0,
        max_abs_vega: float = 5000.0,
        max_open_positions: int = 2,
        require_positive_margin: bool = True,
    ) -> None:
        self.max_spread_pct = max_spread_pct
        self.min_liquidity_score = min_liquidity_score
        self.reject_below_rr = reject_below_rr
        self.max_abs_delta = max_abs_delta
        self.max_abs_gamma = max_abs_gamma
        self.max_abs_vega = max_abs_vega
        self.max_open_positions = max_open_positions
        self.require_positive_margin = require_positive_margin

    def check(self, strike: StrikeSelectionResult, rr: RiskRewardResult, chain: OptionChainSnapshot, news: NewsEventSnapshot, portfolio: PortfolioRiskSnapshot | None = None, data_quality_reasons: List[str] | None = None) -> Tuple[bool, List[str]]:
        reasons: List[str] = []
        data_quality_reasons = data_quality_reasons or []
        if data_quality_reasons and data_quality_reasons != ["Data quality approved"]:
            reasons.extend([f"Data quality failed: {r}" for r in data_quality_reasons])
        if chain.liquidity_score < self.min_liquidity_score:
            reasons.append(f"Liquidity too low: {chain.liquidity_score:.1f}")
        if chain.spread_score < 40:
            reasons.append(f"Spread quality too weak: {chain.spread_score:.1f}")
        if chain.stale_rows > 0:
            reasons.append(f"Option chain contains stale/weak rows: {chain.stale_rows}")
        if rr.rr_ratio < self.reject_below_rr:
            reasons.append(f"RR below hard threshold: {rr.rr_ratio:.2f}")
        if not rr.approved:
            reasons.append(rr.reason)
        if news.high_impact_nearby:
            reasons.append("High-impact event nearby")
        for leg in strike.legs:
            if leg.price is None or leg.price <= 0:
                reasons.append(f"Invalid reference price for {leg.symbol_hint}")
        if portfolio:
            if not portfolio.approved:
                reasons.extend(portfolio.reasons)
            if self.require_positive_margin and portfolio.margin_available <= 0:
                reasons.append(f"INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN: margin_available={portfolio.margin_available}")
            if abs(portfolio.net_delta) > self.max_abs_delta:
                reasons.append(f"Net delta exposure too high: {portfolio.net_delta:.2f}")
            if abs(portfolio.net_gamma) > self.max_abs_gamma:
                reasons.append(f"Net gamma exposure too high: {portfolio.net_gamma:.6f}")
            if abs(portfolio.net_vega) > self.max_abs_vega:
                reasons.append(f"Net vega exposure too high: {portfolio.net_vega:.2f}")
            if portfolio.open_positions >= self.max_open_positions:
                reasons.append(f"Open position limit reached: {portfolio.open_positions}")
        return (len(reasons) == 0, reasons or ["Risk checks passed"])
