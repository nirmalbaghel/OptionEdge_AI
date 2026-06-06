from __future__ import annotations

from typing import Any, Dict, List


class DashboardTranslator:
    """Turns technical prediction output into simple non-trader friendly cards."""

    def build_cards(self, report: Dict[str, Any]) -> List[Dict[str, Any]]:
        return [
            {"title": "Market Bias", "value": report.get("market_move_bias", "NEUTRAL"), "explain": self._mood(report), "status": self._status(report.get("market_move_confidence", 0))},
            {"title": "Next Candle Outlook", "value": report.get("next_candle_bias", "NEUTRAL"), "explain": f"System outlook: {report.get('next_candle_type', '--')}. This is not a guarantee; it is only a probability-based view.", "status": self._status(report.get("next_candle_confidence", 0) * 100)},
            {"title": "Is Trade Allowed?", "value": report.get("trade_permission_impact", "WAIT"), "explain": report.get("simple_action", "Wait for confirmation."), "status": "good" if report.get("trade_permission_impact") == "ALLOW" else "warn"},
            {"title": "Fakeout / trap risk", "value": report.get("fakeout_risk", "MEDIUM"), "explain": "Shows whether a breakout may quickly turn into a trap move.", "status": "bad" if report.get("fakeout_risk") == "HIGH" else "warn" if report.get("fakeout_risk") == "MEDIUM" else "good"},
            {"title": "Option premium risk", "value": report.get("premium_decay_risk", "MEDIUM"), "explain": "Option buyers may lose if premium decays, especially when spot movement is weak.", "status": "bad" if report.get("premium_decay_risk") == "HIGH" else "warn"},
            {"title": "Entry quality", "value": report.get("entry_quality_grade", "C"), "explain": "A is strong, B is acceptable, C is weak, and AVOID means skip the trade.", "status": "good" if report.get("entry_quality_grade") in {"A", "B"} else "bad" if report.get("entry_quality_grade") == "AVOID" else "warn"},
            {"title": "Exit warning", "value": report.get("exit_risk", "LOW"), "explain": "Warning to book profit or tighten trailing SL on open trades.", "status": "bad" if report.get("exit_risk") == "HIGH" else "warn" if report.get("exit_risk") == "MEDIUM" else "good"},
            {"title": "No-trade zone", "value": report.get("no_trade_risk", "LOW"), "explain": "When the market is confusing or choppy, the best trade may be no trade.", "status": "bad" if report.get("no_trade_risk") == "HIGH" else "warn" if report.get("no_trade_risk") == "MEDIUM" else "good"},
        ]

    def _mood(self, report: Dict[str, Any]) -> str:
        b = report.get("market_move_bias", "NEUTRAL")
        if b == "BULLISH": return "Market is attempting to move higher, but confirmation is required."
        if b == "BEARISH": return "Market is showing downside pressure, but confirmation is required."
        return "Market is not showing a clear direction; avoid early entries."

    def _status(self, score: float) -> str:
        return "good" if score >= 68 else "warn" if score >= 48 else "bad"
