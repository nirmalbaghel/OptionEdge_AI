"""Execution package for OptionEdge_AI.

This package is intentionally import-safe: importing it performs no broker calls,
opens no sockets, and places no orders. Runtime actions are coordinated by
explicit orchestrators/controllers.
"""

from .live_execution_hardening import LiveExecutionHardeningGuard
from .restricted_live_dry_run import (
    RestrictedLiveDryRunReadiness,
    RestrictedLiveDryRunReport,
    RestrictedLiveOrderPreviewStateMachine,
)
from .controlled_live_enablement import (
    ControlledLiveEnablementGate,
    ControlledLiveEnablementReport,
    ManualApprovalRecord,
    ControlledLiveStateMachine,
)
from .order_lifecycle_state_machine import (
    OrderIntentLifecycleState,
    OrderLifecycleEvaluation,
    OrderLifecycleParityGuard,
    OrderLifecycleStateMachine,
    OrderLifecycleTransitionError,
)
from .phase7_risk_order_authority import (
    BrokerTruthSnapshot,
    BrokerTruthStore,
    CriticalJournal,
    FillReconciliationEngine,
    IdempotencyGuard,
    KillSwitchHumanOverridePolicy,
    OrderLifecycleManager as Phase7OrderLifecycleManager,
    OrderLifecycleState as Phase7OrderLifecycleState,
    Phase7ExecutionAuthorityResult,
    Phase7ExecutionGateway,
    Phase7OrderSafetyError,
    ProtectionVerifier,
    RiskGateway,
    RiskGatewayDecision,
)

__all__ = [
    "LiveExecutionHardeningGuard",
    "RestrictedLiveDryRunReadiness",
    "RestrictedLiveDryRunReport",
    "RestrictedLiveOrderPreviewStateMachine",
    "ControlledLiveEnablementGate",
    "ControlledLiveEnablementReport",
    "ManualApprovalRecord",
    "ControlledLiveStateMachine",
    "OrderIntentLifecycleState",
    "OrderLifecycleEvaluation",
    "OrderLifecycleParityGuard",
    "OrderLifecycleStateMachine",
    "OrderLifecycleTransitionError",
    "BrokerTruthSnapshot",
    "BrokerTruthStore",
    "CriticalJournal",
    "FillReconciliationEngine",
    "IdempotencyGuard",
    "KillSwitchHumanOverridePolicy",
    "Phase7OrderLifecycleManager",
    "Phase7OrderLifecycleState",
    "Phase7ExecutionAuthorityResult",
    "Phase7ExecutionGateway",
    "Phase7OrderSafetyError",
    "ProtectionVerifier",
    "RiskGateway",
    "RiskGatewayDecision",
]
