"""Live-ready position management and partial-exit intelligence.

This package is shared by PAPER, SHADOW, RESTRICTED and LIVE modes.  The
analysis/decision logic remains identical; only the execution adapter changes.
"""
from .models import ManagedPosition, PositionLegState, PartialExitDecision, ExitAction, PositionLifecycleEvent
from .scale_out_policy import ScaleOutPolicyEngine
from .partial_exit_engine import PartialExitEngine
from .position_lifecycle_tracker import PositionLifecycleTracker
from .exit_order_router import ExitOrderRouter
from .trailing_stop_manager import TrailingStopManager
from .breakeven_stop_manager import BreakevenStopManager

from .trade_signature_builder import TradeSignatureBuilder, TradeSignatureDetails
from .active_position_index import ActivePositionIndex, ActivePositionRecord
from .duplicate_trade_guard import DuplicateTradeGuard, DuplicateGuardDecision
from .pre_execution_position_gate import PreExecutionPositionGate
from .trade_lifecycle_intelligence import TradeLifecycleIntelligence
