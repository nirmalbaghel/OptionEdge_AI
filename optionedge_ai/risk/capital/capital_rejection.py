from __future__ import annotations

from enum import Enum


class CapitalRejectionReason(str, Enum):
    CAPITAL_LAYER_DISABLED = "CAPITAL_LAYER_DISABLED"
    CAPITAL_LIMIT_EXCEEDED = "CAPITAL_LIMIT_EXCEEDED"
    INSUFFICIENT_AVAILABLE_CAPITAL = "INSUFFICIENT_AVAILABLE_CAPITAL"
    MIN_CAPITAL_REQUIRED_NOT_MET = "MIN_CAPITAL_REQUIRED_NOT_MET"
    DAILY_LOSS_LIMIT_REACHED = "DAILY_LOSS_LIMIT_REACHED"
    MAX_OPEN_TRADES_REACHED = "MAX_OPEN_TRADES_REACHED"
    MAX_TRADES_PER_DAY_REACHED = "MAX_TRADES_PER_DAY_REACHED"
    CAPITAL_BUFFER_VIOLATED = "CAPITAL_BUFFER_VIOLATED"
    BROKER_BALANCE_INSUFFICIENT = "BROKER_BALANCE_INSUFFICIENT"
    BROKER_WALLET_UNAVAILABLE = "BROKER_WALLET_UNAVAILABLE"
    PAPER_WALLET_INSUFFICIENT = "PAPER_WALLET_INSUFFICIENT"
    INVALID_TRADE_PRICE_OR_QUANTITY = "INVALID_TRADE_PRICE_OR_QUANTITY"


USER_FRIENDLY_MESSAGES = {
    CapitalRejectionReason.CAPITAL_LIMIT_EXCEEDED.value: "Trade rejected because the required capital exceeds the allowed per-trade capital limit.",
    CapitalRejectionReason.INSUFFICIENT_AVAILABLE_CAPITAL.value: "Trade rejected because available capital is insufficient.",
    CapitalRejectionReason.MIN_CAPITAL_REQUIRED_NOT_MET.value: "Trade rejected because the minimum required capital is not available.",
    CapitalRejectionReason.DAILY_LOSS_LIMIT_REACHED.value: "Trade rejected because the daily loss limit has been reached.",
    CapitalRejectionReason.MAX_OPEN_TRADES_REACHED.value: "Trade rejected because the maximum open trades limit has been reached.",
    CapitalRejectionReason.MAX_TRADES_PER_DAY_REACHED.value: "Trade rejected because the maximum trades-per-day limit has been reached.",
    CapitalRejectionReason.CAPITAL_BUFFER_VIOLATED.value: "Trade rejected because it would violate the capital buffer rule.",
    CapitalRejectionReason.BROKER_BALANCE_INSUFFICIENT.value: "Live trade rejected because broker wallet balance is insufficient for the configured system capital.",
    CapitalRejectionReason.BROKER_WALLET_UNAVAILABLE.value: "Live trade rejected because the broker wallet could not be verified safely.",
    CapitalRejectionReason.PAPER_WALLET_INSUFFICIENT.value: "Paper trade rejected because the paper wallet does not have enough virtual capital.",
    CapitalRejectionReason.INVALID_TRADE_PRICE_OR_QUANTITY.value: "Trade rejected because the option price or quantity is invalid.",
}


def user_message(reason_code: str, fallback: str = "Trade rejected by capital safety rule.") -> str:
    return USER_FRIENDLY_MESSAGES.get(str(reason_code), fallback)
