from __future__ import annotations
from typing import Any, Dict

class TradeSetupCardBuilder:
    """Build compact professional Telegram cards for trade setup/avoid alerts."""
    def build(self, setup: Dict[str, Any]) -> str:
        reasons = "\n".join("✅ " + str(r) for r in setup.get("reasons", [])[:8]) or "No reasons supplied"
        risk = setup.get("risk", "MEDIUM")
        return (
            f"⚡ OptionEdge_AI Trade Setup\n\n"
            f"Instrument: {setup.get('instrument', 'NA')}\n"
            f"Direction: {setup.get('direction', 'NA')}\n"
            f"Grade: {setup.get('trade_grade', 'NA')}\n"
            f"Confidence: {setup.get('confidence', 'NA')}%\n\n"
            f"Entry Zone: {setup.get('entry_zone', 'NA')}\n"
            f"SL: {setup.get('stop_loss', 'NA')}\n"
            f"Target 1: {setup.get('target_1', 'NA')}\n"
            f"Target 2: {setup.get('target_2', 'NA')}\n\n"
            f"Reason:\n{reasons}\n\n"
            f"Risk: {risk}"
        )
