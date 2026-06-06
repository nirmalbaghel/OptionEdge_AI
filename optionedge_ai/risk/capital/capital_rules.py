from __future__ import annotations

from .capital_config import CapitalConfig
from .capital_rejection import CapitalRejectionReason
from .position_sizer import PositionSizeEstimate
from .wallet_snapshot import WalletSnapshot


class CapitalRules:
    def __init__(self, config: CapitalConfig):
        self.config = config

    def validate(self, wallet: WalletSnapshot, estimate: PositionSizeEstimate, allowed_capital: float) -> tuple[bool, str | None, str]:
        mode = str(wallet.mode or "PAPER").upper()
        if mode in {"LIVE", "RESTRICTED"} and not wallet.healthy and self.config.live_fail_closed_on_broker_wallet_error:
            return False, CapitalRejectionReason.BROKER_WALLET_UNAVAILABLE.value, "Broker wallet could not be verified safely before live order placement."
        if estimate.requested_quantity <= 0 or estimate.required_capital <= 0:
            return False, CapitalRejectionReason.INVALID_TRADE_PRICE_OR_QUANTITY.value, "Invalid trade quantity or option price; capital cannot be calculated safely."
        if wallet.daily_pnl <= -abs(wallet.configured_capital * self.config.max_daily_loss_pct / 100.0):
            return False, CapitalRejectionReason.DAILY_LOSS_LIMIT_REACHED.value, "Daily loss limit reached. New trades are blocked."
        if wallet.open_trades >= int(self.config.max_open_trades):
            return False, CapitalRejectionReason.MAX_OPEN_TRADES_REACHED.value, "Maximum open trades limit reached."
        if wallet.trades_today >= int(self.config.max_trades_per_day):
            return False, CapitalRejectionReason.MAX_TRADES_PER_DAY_REACHED.value, "Maximum trades per day limit reached."
        if wallet.available_capital < self.config.min_capital_required_per_trade:
            code = CapitalRejectionReason.PAPER_WALLET_INSUFFICIENT.value if mode in {"PAPER", "SHADOW", "RESEARCH"} else CapitalRejectionReason.BROKER_BALANCE_INSUFFICIENT.value
            return False, code, "Available capital is below the configured minimum capital required per trade."
        if estimate.required_capital > wallet.available_capital:
            code = CapitalRejectionReason.PAPER_WALLET_INSUFFICIENT.value if mode in {"PAPER", "SHADOW", "RESEARCH"} else CapitalRejectionReason.BROKER_BALANCE_INSUFFICIENT.value
            return False, code, "Required capital is higher than available wallet capital."
        buffer_amount = wallet.configured_capital * self.config.capital_buffer_pct / 100.0
        if wallet.available_capital - estimate.required_capital < buffer_amount:
            return False, CapitalRejectionReason.CAPITAL_BUFFER_VIOLATED.value, "Trade would violate the configured capital buffer."
        if estimate.required_capital > allowed_capital:
            return False, CapitalRejectionReason.CAPITAL_LIMIT_EXCEEDED.value, "Required capital exceeds allowed per-trade capital limit."
        return True, None, "Capital rules approved the trade."
