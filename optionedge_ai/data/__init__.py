"""Data package for OptionEdge_AI.

This package is intentionally import-safe: importing it performs no broker calls,
opens no sockets, and places no orders. Runtime actions are coordinated by
explicit orchestrators/controllers.
"""

__all__: list[str] = []
from .reliable_market_data_recorder import ReliableMarketDataRecorder
from .market_data_quality_guard import MarketDataQualityGuard
from .websocket_recovery_manager import WebsocketRecoveryManager
from .broker_desync_detector import BrokerDesyncDetector
from .instrument_universe import (
    InstrumentContract,
    InstrumentUniverseBuilder,
    InstrumentUniverseSnapshot,
    InstrumentUniverseStore,
    UniverseReadinessState,
)
from .subscription_planner import SubscriptionCandidate, SubscriptionMode, SubscriptionPlan, SubscriptionPlanner

__all__ = [
    "BrokerDesyncDetector",
    "InstrumentContract",
    "InstrumentUniverseBuilder",
    "InstrumentUniverseSnapshot",
    "InstrumentUniverseStore",
    "MarketDataQualityGuard",
    "ReliableMarketDataRecorder",
    "SubscriptionCandidate",
    "SubscriptionMode",
    "SubscriptionPlan",
    "SubscriptionPlanner",
    "UniverseReadinessState",
    "WebsocketRecoveryManager",
]
