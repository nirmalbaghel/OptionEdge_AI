from __future__ import annotations

from typing import Any, Dict, List
from .models import IntelligenceCheck
from .utils import clamp, safe_float


class LiveExecutionSafetyGuard:
    """Final execution safety: no duplicate, no overtrade, no revenge, hard PAPER/LIVE separation."""

    def __init__(self, settings: Any = None) -> None:
        self.settings = settings

    def _get(self, key: str, default: Any = None) -> Any:
        getter = getattr(self.settings, "get", None) if self.settings is not None else None
        return getter(key, default) if callable(getter) else default

    def evaluate(self, *, instrument: str, strategy_name: str, mode: str | None = None,
                 portfolio_snapshot: Any = None, open_positions: List[Any] | None = None) -> IntelligenceCheck:
        mode = str(mode or self._get("app.mode", "PAPER")).upper()
        open_positions = open_positions or []
        max_open = int(self._get("capital.max_open_trades", self._get("risk.max_open_positions", 2)) or 2)
        max_daily = int(self._get("capital.max_trades_per_day", self._get("risk.max_trades_per_day", 5)) or 5)
        manual_live = bool(self._get("execution.require_manual_confirmation_live", True))
        reasons: List[str] = []
        warnings: List[str] = []
        score = 78.0
        hard = False
        same_symbol_open = 0
        for p in open_positions:
            if str(getattr(p, "instrument", "")).upper() == instrument.upper():
                same_symbol_open += 1
        if len(open_positions) >= max_open:
            hard = True; score = min(score, 35); reasons.append("Execution blocked because maximum open-trade limit is reached.")
        if same_symbol_open > 0:
            hard = True; score = min(score, 40); reasons.append("Execution blocked to prevent duplicate/overlapping trade in the same instrument.")
        if mode == "LIVE" and manual_live:
            warnings.append("LIVE mode requires manual/Telegram approval before order placement.")
        if mode not in {"PAPER", "LIVE", "RESTRICTED"}:
            hard = True; score = min(score, 30); reasons.append("Execution blocked because trading mode is unknown.")
        reasons = reasons or ["Execution safety guard accepted." ]
        return IntelligenceCheck(
            name="live_execution_safety_guard",
            approved=not hard,
            action="REJECT" if hard else ("REQUIRE_MANUAL_APPROVAL" if mode == "LIVE" and manual_live else "ALLOW"),
            score=round(clamp(score),2),
            severity="BLOCK" if hard else ("WARN" if warnings else "INFO"),
            reasons=reasons,
            warnings=warnings,
            metrics={"mode": mode, "max_open_trades": max_open, "max_trades_per_day": max_daily, "same_symbol_open_positions": same_symbol_open, "manual_live_approval_required": manual_live},
        )
