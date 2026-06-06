from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True)
class CapitalConfig:
    """Config-backed capital discipline for PAPER and LIVE.

    This config intentionally sits outside the normal risk/margin settings so
    the user can cap the system's trading capital even when the broker account
    has more money available.
    """

    enabled: bool = True
    starting_capital: float = 50_000.0
    enforce_in_paper: bool = True
    enforce_in_live: bool = True
    max_capital_per_trade_pct: float = 10.0
    max_risk_per_trade_pct: float = 1.0
    max_daily_loss_pct: float = 3.0
    max_open_trades: int = 2
    max_trades_per_day: int = 5
    capital_buffer_pct: float = 10.0
    min_capital_required_per_trade: float = 1_000.0
    allow_margin_leverage: bool = False
    short_option_margin_multiplier: float = 6.0
    live_fail_closed_on_broker_wallet_error: bool = True
    paper_wallet_state_path: str = "data/capital/paper_wallet.json"
    capital_events_path: str = "data/logs/capital_events"
    small_capital_intelligence: Dict[str, Any] | None = None

    @classmethod
    def from_settings(cls, settings: Any) -> "CapitalConfig":
        def get(key: str, default: Any) -> Any:
            try:
                return settings.get(f"capital.{key}", default)
            except Exception:
                return default

        # Backward-compatible fallback from old risk.simulated_capital if user has
        # not yet added the new capital block.
        fallback_capital = 50_000.0
        try:
            fallback_capital = float(settings.get("risk.simulated_capital", fallback_capital) or fallback_capital)
        except Exception:
            pass

        return cls(
            enabled=bool(get("enabled", True)),
            starting_capital=float(get("starting_capital", fallback_capital) or fallback_capital),
            enforce_in_paper=bool(get("enforce_in_paper", True)),
            enforce_in_live=bool(get("enforce_in_live", True)),
            max_capital_per_trade_pct=float(get("max_capital_per_trade_pct", 10.0) or 10.0),
            max_risk_per_trade_pct=float(get("max_risk_per_trade_pct", 1.0) or 1.0),
            max_daily_loss_pct=float(get("max_daily_loss_pct", 3.0) or 3.0),
            max_open_trades=int(get("max_open_trades", 2) or 2),
            max_trades_per_day=int(get("max_trades_per_day", 5) or 5),
            capital_buffer_pct=float(get("capital_buffer_pct", 10.0) or 10.0),
            min_capital_required_per_trade=float(get("min_capital_required_per_trade", 1000.0) or 1000.0),
            allow_margin_leverage=bool(get("allow_margin_leverage", False)),
            short_option_margin_multiplier=float(get("short_option_margin_multiplier", 6.0) or 6.0),
            live_fail_closed_on_broker_wallet_error=bool(get("live_fail_closed_on_broker_wallet_error", True)),
            paper_wallet_state_path=str(get("paper_wallet_state_path", "data/capital/paper_wallet.json") or "data/capital/paper_wallet.json"),
            capital_events_path=str(get("capital_events_path", "data/logs/capital_events") or "data/logs/capital_events"),
            small_capital_intelligence={
                "enabled": bool(settings.get("small_capital_intelligence.enabled", True)),
                "min_capital_efficiency_score": float(settings.get("small_capital_intelligence.min_capital_efficiency_score", 62.0)),
                "micro_capital_min_score": float(settings.get("small_capital_intelligence.micro_capital_min_score", 78.0)),
                "allow_b_grade_reduced_size": bool(settings.get("small_capital_intelligence.allow_b_grade_reduced_size", True)),
                "allow_c_grade_paper_tracking": bool(settings.get("small_capital_intelligence.allow_c_grade_paper_tracking", True)),
                "max_capital_use_pct": float(settings.get("small_capital_intelligence.max_capital_use_pct", 4.0)),
                "same_day_min_pop": float(settings.get("small_capital_intelligence.same_day_min_pop", 0.56)),
                "same_day_min_rr": float(settings.get("small_capital_intelligence.same_day_min_rr", 1.65)),
                "same_day_max_premium_capital_pct": float(settings.get("small_capital_intelligence.same_day_max_premium_capital_pct", 1.75)),
                "same_day_min_expected_move_to_decay": float(settings.get("small_capital_intelligence.same_day_min_expected_move_to_decay", 1.20)),
                "same_day_min_capital_efficiency_score": float(settings.get("small_capital_intelligence.same_day_min_capital_efficiency_score", 78.0)),
                "max_iv_rv_ratio_for_debit": float(settings.get("small_capital_intelligence.max_iv_rv_ratio_for_debit", 1.45)),
                "max_iv_rank_for_debit": float(settings.get("small_capital_intelligence.max_iv_rank_for_debit", 72.0)),
                "max_daily_risk_pct": float(settings.get("small_capital_intelligence.max_daily_risk_pct", 2.0)),
                "max_open_exposure_pct": float(settings.get("small_capital_intelligence.max_open_exposure_pct", 8.0)),
                "max_capital_blocked_pct": float(settings.get("small_capital_intelligence.max_capital_blocked_pct", 10.0)),
            },
        )

    def enforce_for_mode(self, mode: str) -> bool:
        mode = str(mode or "PAPER").upper()
        if not self.enabled:
            return False
        if mode in {"PAPER", "SHADOW", "RESEARCH"}:
            return self.enforce_in_paper
        if mode in {"LIVE", "RESTRICTED"}:
            return self.enforce_in_live
        return True
