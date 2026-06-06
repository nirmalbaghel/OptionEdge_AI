from __future__ import annotations
from enum import Enum

class TradingMode(str, Enum):
    RESEARCH = "RESEARCH"
    PAPER = "PAPER"
    SHADOW = "SHADOW"
    RESTRICTED = "RESTRICTED"
    LIVE = "LIVE"

class Instrument(str, Enum):
    NIFTY = "NIFTY"
    BANKNIFTY = "BANKNIFTY"

class OptionType(str, Enum):
    CE = "CE"
    PE = "PE"

class TransactionType(str, Enum):
    BUY = "BUY"
    SELL = "SELL"

class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    SL = "SL"
    SL_M = "SL-M"

class StrategyFamily(str, Enum):
    VOLATILITY_SELLING = "VOLATILITY_SELLING"
    VOLATILITY_BUYING = "VOLATILITY_BUYING"
    DIRECTIONAL_SPREADS = "DIRECTIONAL_SPREADS"
    SKEW_RATIO = "SKEW_RATIO"
    MICROSTRUCTURE = "MICROSTRUCTURE"
    ARBITRAGE = "ARBITRAGE"

class MarketRegime(str, Enum):
    TREND_UP = "TREND_UP"
    TREND_DOWN = "TREND_DOWN"
    SIDEWAYS = "SIDEWAYS"
    CHOPPY = "CHOPPY"
    BREAKOUT = "BREAKOUT"
    RANGE_EXPANSION = "RANGE_EXPANSION"
    LOW_VOL = "LOW_VOL"
    HIGH_VOL = "HIGH_VOL"
    EVENT_RISK = "EVENT_RISK"
    EXPIRY_GAMMA = "EXPIRY_GAMMA"
    NO_TRADE = "NO_TRADE"

class DecisionStatus(str, Enum):
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    NO_TRADE = "NO_TRADE"
    WATCHLIST = "WATCHLIST"

class StorageType(str, Enum):
    CSV = "CSV"
    DB = "DB"
