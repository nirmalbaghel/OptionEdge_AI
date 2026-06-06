from __future__ import annotations
from typing import Any, Dict


def _f(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _i(value: Any, default: int = 0) -> int:
    try:
        if value in (None, "", "None", "null"):
            return default
        return int(float(value))
    except Exception:
        return default


class SmallCapitalExposureLimitEngine:
    """Daily risk/open exposure/capital-blocked enforcement for small-capital accounts.

    The engine is intentionally deterministic and data-driven.  It never invents
    trade history; it only acts on state supplied by live wallet/order/trade logs.
    Missing state is treated as zero exposure, but broker/read failures should be
    handled by the broker-truth gate before this layer.
    """

    def __init__(self, config: Dict[str, Any] | None = None) -> None:
        cfg = config or {}
        self.max_daily_risk_pct = float(cfg.get("max_daily_risk_pct", 2.0))
        self.max_open_exposure_pct = float(cfg.get("max_open_exposure_pct", 8.0))
        self.max_capital_blocked_pct = float(cfg.get("max_capital_blocked_pct", 10.0))
        self.max_trades_per_day_micro = int(cfg.get("max_trades_per_day_micro", 1))
        self.max_trades_per_day_small = int(cfg.get("max_trades_per_day_small", 2))
        self.max_consecutive_losses = int(cfg.get("max_consecutive_losses", 2))
        self.win_streak_throttle_after = int(cfg.get("win_streak_throttle_after", 3))

    def evaluate(self, *, candidate: Dict[str, Any], available_capital: float, required_capital: float, max_risk_allowed: float, growth_phase: str) -> Dict[str, Any]:
        cap = max(_f(available_capital), 0.0)
        required = max(_f(required_capital), 0.0)
        open_exposure = max(_f(candidate.get("open_exposure") or candidate.get("current_open_exposure") or candidate.get("capital_at_risk")), 0.0)
        capital_blocked = max(_f(candidate.get("capital_blocked") or candidate.get("current_capital_blocked")), 0.0)
        daily_realized_loss = max(abs(_f(candidate.get("daily_realized_loss") or candidate.get("realized_loss_today"))), 0.0)
        trades_today = _i(candidate.get("trades_today") or candidate.get("executed_trades_today"))
        consecutive_losses = _i(candidate.get("consecutive_losses") or candidate.get("loss_streak"))
        winning_streak = _i(candidate.get("winning_streak") or candidate.get("win_streak"))

        reasons: list[str] = []
        max_trades = self.max_trades_per_day_micro if growth_phase in {"MICRO_CAPITAL", "DEFENSIVE_RECOVERY"} else self.max_trades_per_day_small
        daily_loss_limit = cap * self.max_daily_risk_pct / 100.0
        open_exposure_limit = cap * self.max_open_exposure_pct / 100.0
        capital_block_limit = cap * self.max_capital_blocked_pct / 100.0

        if trades_today >= max_trades:
            reasons.append(f"Daily trade count {trades_today} has reached small-capital limit {max_trades}.")
        if daily_realized_loss >= daily_loss_limit > 0:
            reasons.append(f"Daily realized loss {daily_realized_loss:.2f} reached limit {daily_loss_limit:.2f}.")
        if open_exposure + required > open_exposure_limit > 0:
            reasons.append(f"Open exposure after trade {(open_exposure + required):.2f} exceeds limit {open_exposure_limit:.2f}.")
        if capital_blocked + required > capital_block_limit > 0:
            reasons.append(f"Capital blocked after trade {(capital_blocked + required):.2f} exceeds limit {capital_block_limit:.2f}.")
        if consecutive_losses >= self.max_consecutive_losses:
            reasons.append(f"Consecutive loss count {consecutive_losses} requires throttle/cooldown.")

        throttle = "NONE"
        if winning_streak >= self.win_streak_throttle_after:
            throttle = "ANTI_OVERSIZE_AFTER_WIN_STREAK"
        if consecutive_losses > 0:
            throttle = "LOSS_CLUSTER_THROTTLE" if consecutive_losses >= self.max_consecutive_losses else "CAUTION_AFTER_LOSS"

        return {
            "approved": not reasons,
            "status": "PASS" if not reasons else "BLOCKED",
            "reasons": reasons,
            "throttle": throttle,
            "max_trades_allowed": max_trades,
            "trades_today": trades_today,
            "daily_loss_limit": round(daily_loss_limit, 2),
            "daily_realized_loss": round(daily_realized_loss, 2),
            "open_exposure_limit": round(open_exposure_limit, 2),
            "open_exposure_after_trade": round(open_exposure + required, 2),
            "capital_block_limit": round(capital_block_limit, 2),
            "capital_blocked_after_trade": round(capital_blocked + required, 2),
            "consecutive_losses": consecutive_losses,
            "winning_streak": winning_streak,
        }
