from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Any, Dict


@dataclass(frozen=True)
class WalletSnapshot:
    mode: str
    configured_capital: float
    available_capital: float
    used_capital: float = 0.0
    blocked_capital: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    daily_pnl: float = 0.0
    open_trades: int = 0
    trades_today: int = 0
    broker_available_capital: float | None = None
    effective_capital: float = 0.0
    wallet_source: str = "UNKNOWN"
    healthy: bool = True
    warnings: list[str] | None = None
    timestamp: str = ""

    def __post_init__(self) -> None:
        if not self.timestamp:
            object.__setattr__(self, "timestamp", datetime.now().isoformat())
        if self.effective_capital <= 0:
            object.__setattr__(self, "effective_capital", self.available_capital)
        if self.warnings is None:
            object.__setattr__(self, "warnings", [])

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
