from __future__ import annotations

from typing import Any

from optionedge_ai.data_truth.models import DataTruthResult


class StaleQuoteKillSwitch:
    """Optional bridge that pauses trading when Data Truth says market truth is unsafe."""

    def __init__(self, settings: Any = None):
        self.settings = settings
        self.pause_on_block = bool(self._get("data_truth.pause_trading_on_block", False))

    def apply(self, result: DataTruthResult, kill_switch: Any = None) -> None:
        if not self.pause_on_block or result.approved or kill_switch is None:
            return
        if hasattr(kill_switch, "pause_trading"):
            kill_switch.pause_trading(result.reason or "DATA_TRUTH_BLOCKED", source="DATA_TRUTH")

    def _get(self, key: str, default: Any = None) -> Any:
        return getattr(self.settings, "get", lambda k, d=None: d)(key, default)
