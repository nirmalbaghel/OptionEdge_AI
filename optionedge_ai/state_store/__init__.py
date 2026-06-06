"""State Store package for OptionEdge_AI.

This package is intentionally import-safe: importing it performs no broker calls,
opens no sockets, and places no orders. Runtime actions are coordinated by
explicit orchestrators/controllers.
"""

from .candle_feature_state import (
    CandleStateBuilder,
    CandleStateSnapshot,
    FeatureStateSnapshot,
    FeatureStateStore,
    MTFStateSnapshot,
    MTFStateStore,
)
from .decision_snapshot import DedicatedStateStoreSnapshotProvider, DecisionSnapshotEnvelope, HotPathPurityGuard, SnapshotReadService
from .execution_readiness_state import (
    BrokerTruthStore,
    ExecutionReadinessSnapshot,
    ExecutionReadinessStateStore,
    IdempotencyStateStore,
    OrderPermissionReadinessBuilder,
    PositionStateStore,
    RiskStateStore,
)
from .option_chain_state import OptionChainStateSnapshot, OptionChainStateStore, OptionChainStrikeState
from .prepared_state_assembler import PreparedStateAssembler, PreparedStateAssemblyResult
from .readiness_promotion import ReadinessPromotionGate, ReadinessPromotionResult
from .versioned_decision_state_store import VersionedDecisionStateRecord, VersionedDecisionStateStore
from .versioned_layer_store import PROFESSIONAL_STATE_LAYERS, VersionedLayerRecord, VersionedStateLayerStore
from .live_data_contracts import (
    DepthInvariantFlags,
    InstrumentIdentity,
    LiveDataAdapterContract,
    MarketDataSourceType,
    OptionChainCoverageState,
    OptionQuoteState,
    QuoteStateStore,
    QuoteInvariantFlags,
    QuoteState,
    QuoteStateRecord,
    SelectedLegExecutableState,
    UnderlyingQuoteState,
    live_data_adapter_contract_from_option_rows,
    quote_state_from_mapping,
)

__all__ = [
    "BrokerTruthStore",
    "DedicatedStateStoreSnapshotProvider",
    "DecisionSnapshotEnvelope",
    "DepthInvariantFlags",
    "CandleStateBuilder",
    "CandleStateSnapshot",
    "ExecutionReadinessSnapshot",
    "ExecutionReadinessStateStore",
    "FeatureStateSnapshot",
    "FeatureStateStore",
    "HotPathPurityGuard",
    "InstrumentIdentity",
    "LiveDataAdapterContract",
    "MarketDataSourceType",
    "MTFStateSnapshot",
    "MTFStateStore",
    "IdempotencyStateStore",
    "OptionChainCoverageState",
    "OptionChainStateSnapshot",
    "OptionChainStateStore",
    "OptionChainStrikeState",
    "OptionQuoteState",
    "OrderPermissionReadinessBuilder",
    "PositionStateStore",
    "PreparedStateAssembler",
    "PreparedStateAssemblyResult",
    "QuoteInvariantFlags",
    "QuoteState",
    "QuoteStateRecord",
    "QuoteStateStore",
    "ReadinessPromotionGate",
    "ReadinessPromotionResult",
    "RiskStateStore",
    "SelectedLegExecutableState",
    "SnapshotReadService",
    "UnderlyingQuoteState",
    "VersionedDecisionStateRecord",
    "VersionedLayerRecord",
    "VersionedDecisionStateStore",
    "VersionedStateLayerStore",
    "PROFESSIONAL_STATE_LAYERS",
    "live_data_adapter_contract_from_option_rows",
    "quote_state_from_mapping",
]
