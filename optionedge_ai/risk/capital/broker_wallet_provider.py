from __future__ import annotations

from typing import Any, Dict

from .capital_config import CapitalConfig
from .wallet_provider_interface import WalletProviderInterface
from .wallet_snapshot import WalletSnapshot


class BrokerWalletProvider(WalletProviderInterface):
    """LIVE wallet reader that caps usable broker money by config capital."""

    def __init__(self, broker: Any, config: CapitalConfig, position_tracker: Any | None = None):
        self.broker = broker
        self.config = config
        self.position_tracker = position_tracker

    def get_wallet_snapshot(self) -> WalletSnapshot:
        configured = float(self.config.starting_capital)
        warnings: list[str] = []
        broker_available = 0.0
        healthy = True
        try:
            margins = self.broker.margins() if self.broker is not None and hasattr(self.broker, "margins") else {}
            broker_available = self._extract_available_cash(margins)
            if broker_available <= 0:
                warnings.append("Broker wallet returned zero/invalid available capital")
                healthy = False
        except Exception as exc:
            warnings.append(f"Broker wallet read failed: {exc!r}")
            healthy = False
            broker_available = 0.0
        effective = min(configured, broker_available) if broker_available > 0 else 0.0
        open_trades = self._open_trade_count()
        return WalletSnapshot(
            mode="LIVE",
            configured_capital=round(configured, 2),
            available_capital=round(effective, 2),
            used_capital=round(max(0.0, configured - effective), 2),
            blocked_capital=0.0,
            realized_pnl=0.0,
            unrealized_pnl=0.0,
            daily_pnl=0.0,
            open_trades=open_trades,
            trades_today=0,
            broker_available_capital=round(broker_available, 2),
            effective_capital=round(effective, 2),
            wallet_source="BROKER_WALLET",
            healthy=healthy,
            warnings=warnings,
        )

    def _extract_available_cash(self, margins: Dict[str, Any]) -> float:
        if not isinstance(margins, dict):
            return 0.0
        equity = margins.get("equity", {}) if isinstance(margins.get("equity", {}), dict) else {}
        available = equity.get("available", {}) if isinstance(equity.get("available", {}), dict) else {}
        candidates = [
            available.get("cash"),
            available.get("live_balance"),
            available.get("opening_balance"),
            equity.get("net"),
            margins.get("available_cash"),
            margins.get("cash"),
        ]
        for value in candidates:
            try:
                v = float(value or 0.0)
                if v > 0:
                    return v
            except Exception:
                continue
        return 0.0

    def _open_trade_count(self) -> int:
        if self.position_tracker is None:
            return 0
        try:
            return len([p for p in self.position_tracker.load_open_positions() if str(getattr(p, "mode", "")).upper() in {"LIVE", "RESTRICTED"}])
        except Exception:
            return 0
