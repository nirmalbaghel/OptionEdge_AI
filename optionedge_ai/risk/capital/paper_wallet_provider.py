from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List

from optionedge_ai.position_management.models import ManagedPosition
from optionedge_ai.pricing.position_price_utils import strategy_required_capital
from .capital_config import CapitalConfig
from .wallet_provider_interface import WalletProviderInterface
from .wallet_snapshot import WalletSnapshot


class PaperWalletProvider(WalletProviderInterface):
    """Persistent virtual wallet for paper/shadow trading.

    The wallet is intentionally treated as real capital: open paper positions
    block capital, realized/unrealized P&L are reflected, and restarts do not
    reset the account unless the user deletes the state file or changes config.
    """

    def __init__(self, config: CapitalConfig, position_tracker: Any | None = None):
        self.config = config
        self.position_tracker = position_tracker
        self.path = Path(config.paper_wallet_state_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._ensure_state()

    def get_wallet_snapshot(self) -> WalletSnapshot:
        state = self._load_state()
        positions = self._load_positions()
        blocked = self._blocked_from_positions(positions)
        unrealized = sum(float(getattr(p, "unrealized_pnl", 0.0) or 0.0) for p in positions)
        realized = float(state.get("realized_pnl", 0.0) or 0.0)
        configured = float(self.config.starting_capital)
        manual_blocked = float(state.get("manual_blocked_capital", 0.0) or 0.0)
        blocked_total = max(blocked, manual_blocked)
        available = max(0.0, configured + realized + unrealized - blocked_total)
        trades_today = int(state.get("trades_today", {}).get(date.today().isoformat(), 0) or 0)
        daily_pnl = float(state.get("daily_pnl", {}).get(date.today().isoformat(), 0.0) or 0.0) + unrealized
        return WalletSnapshot(
            mode="PAPER",
            configured_capital=round(configured, 2),
            available_capital=round(available, 2),
            used_capital=round(max(0.0, configured - available), 2),
            blocked_capital=round(blocked_total, 2),
            realized_pnl=round(realized, 2),
            unrealized_pnl=round(unrealized, 2),
            daily_pnl=round(daily_pnl, 2),
            open_trades=len(positions),
            trades_today=trades_today,
            broker_available_capital=None,
            effective_capital=round(available, 2),
            wallet_source="PAPER_WALLET",
            healthy=True,
            warnings=[],
        )

    def register_open_trade(self, required_capital: float) -> None:
        state = self._load_state()
        today = date.today().isoformat()
        state.setdefault("trades_today", {})[today] = int(state.setdefault("trades_today", {}).get(today, 0) or 0) + 1
        state["last_open_required_capital"] = round(float(required_capital or 0.0), 2)
        state["updated_at"] = datetime.now().isoformat()
        self._save_state(state)

    def _ensure_state(self) -> None:
        if not self.path.exists():
            self._save_state({
                "created_at": datetime.now().isoformat(),
                "updated_at": datetime.now().isoformat(),
                "starting_capital": float(self.config.starting_capital),
                "realized_pnl": 0.0,
                "daily_pnl": {},
                "trades_today": {},
                "manual_blocked_capital": 0.0,
            })

    def _load_state(self) -> Dict[str, Any]:
        self._ensure_state()
        try:
            return json.loads(self.path.read_text(encoding="utf-8") or "{}")
        except Exception:
            return {}

    def _save_state(self, state: Dict[str, Any]) -> None:
        self.path.write_text(json.dumps(state, indent=2, default=str), encoding="utf-8")

    def _load_positions(self) -> List[ManagedPosition]:
        if self.position_tracker is None:
            return []
        try:
            return [p for p in self.position_tracker.load_open_positions() if str(getattr(p, "mode", "")).upper() in {"PAPER", "SHADOW", "RESEARCH"}]
        except Exception:
            return []

    def _blocked_from_positions(self, positions: List[ManagedPosition]) -> float:
        """Capital blocked by currently open PAPER positions.

        Important: this is not reset every morning. It is derived from persisted
        open_positions.json, so tomorrow's scans use remaining effective capital
        until the open position is closed or explicitly cleared.
        """
        total = 0.0
        for p in positions:
            try:
                cap = strategy_required_capital(
                    getattr(p, "legs", []) or [],
                    strategy=str(getattr(p, "strategy", "") or ""),
                    short_option_margin_multiplier=self.config.short_option_margin_multiplier,
                )
                total += float(cap.get("required_capital", 0.0) or 0.0)
            except Exception:
                # Last-resort conservative fallback for malformed persisted rows.
                for leg in getattr(p, "legs", []) or []:
                    qty = abs(int(getattr(leg, "open_quantity", 0) or getattr(leg, "quantity", 0) or 0))
                    px = float(getattr(leg, "entry_price", 0.0) or 0.0)
                    tx = str(getattr(leg, "transaction", "BUY")).upper()
                    total += px * qty * (max(1.0, self.config.short_option_margin_multiplier) if tx == "SELL" else 1.0)
        return round(total, 2)
