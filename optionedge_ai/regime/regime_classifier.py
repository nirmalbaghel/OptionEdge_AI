from __future__ import annotations
from datetime import datetime
from optionedge_ai.contracts.enums import MarketRegime
from optionedge_ai.contracts.models import MarketSnapshot, OptionChainSnapshot, VolatilitySnapshot, NewsEventSnapshot, RegimeSnapshot
from optionedge_ai.regime.time_of_day import TimeOfDayClassifier


class RegimeClassifier:
    """Deterministic regime classifier with event and time-of-day risk awareness."""

    def __init__(self) -> None:
        self.time_classifier = TimeOfDayClassifier()

    def classify(self, market: MarketSnapshot, chain: OptionChainSnapshot, vol: VolatilitySnapshot, news: NewsEventSnapshot) -> RegimeSnapshot:
        reasons = []
        segment = self.time_classifier.segment(market.timestamp)
        allowed, time_reason = self.time_classifier.trade_allowed(segment)
        reasons.append(time_reason)
        if not allowed:
            return RegimeSnapshot(datetime.now(), MarketRegime.NO_TRADE, 90, 0, 0, 0, 100, reasons, segment)
        if news.high_impact_nearby or news.event_score < 35:
            reasons.append("High-impact event risk detected")
            return RegimeSnapshot(datetime.now(), MarketRegime.EVENT_RISK, 84, 0, 0, 80, 25, reasons, segment)
        day_range_pct = 0.0
        if market.day_high and market.day_low and market.spot_price:
            day_range_pct = (market.day_high - market.day_low) / market.spot_price * 100
        open_gap_pct = 0.0
        if market.day_open and market.spot_price:
            open_gap_pct = (market.spot_price - market.day_open) / market.spot_price * 100
        trend_score = max(0, min(100, 50 + abs(open_gap_pct) * 130))
        range_score = max(0, min(100, 85 - day_range_pct * 30))
        vol_score = min(100, max(0, vol.iv_percentile))
        chop_score = max(0, min(100, 100 - abs(trend_score - 50) - chain.oi_score / 4))
        if segment == "CLOSING_GAMMA":
            reasons.append("Late-day/expiry-gamma risk window")
            return RegimeSnapshot(datetime.now(), MarketRegime.EXPIRY_GAMMA, 76, trend_score, range_score, vol_score, chop_score, reasons, segment)
        if vol.volatility_state in {"HIGH_IV", "IV_EXPANSION", "VOLATILITY_BREAKOUT"} or vol.iv_percentile >= 80:
            reasons.append(f"Volatility state {vol.volatility_state}")
            return RegimeSnapshot(datetime.now(), MarketRegime.HIGH_VOL, 74, trend_score, range_score, vol_score, chop_score, reasons, segment)
        if day_range_pct < 0.35 and chain.oi_score >= 55 and chain.ce_oi_wall and chain.pe_oi_wall:
            reasons.append("Compressed range with identifiable OI walls")
            return RegimeSnapshot(datetime.now(), MarketRegime.SIDEWAYS, 76, trend_score, range_score, vol_score, chop_score, reasons, segment)
        if open_gap_pct > 0.22:
            reasons.append("Price above open with bullish directional pressure")
            return RegimeSnapshot(datetime.now(), MarketRegime.TREND_UP, 70, trend_score, range_score, vol_score, chop_score, reasons, segment)
        if open_gap_pct < -0.22:
            reasons.append("Price below open with bearish directional pressure")
            return RegimeSnapshot(datetime.now(), MarketRegime.TREND_DOWN, 70, trend_score, range_score, vol_score, chop_score, reasons, segment)
        if day_range_pct > 0.75:
            reasons.append("Range expansion detected")
            return RegimeSnapshot(datetime.now(), MarketRegime.RANGE_EXPANSION, 68, trend_score, range_score, vol_score, chop_score, reasons, segment)
        reasons.append("No strong trend; choppy regime")
        return RegimeSnapshot(datetime.now(), MarketRegime.CHOPPY, 58, trend_score, range_score, vol_score, chop_score, reasons, segment)
