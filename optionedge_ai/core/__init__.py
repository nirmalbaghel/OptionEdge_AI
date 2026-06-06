"""Low-level core contracts for scan/decision health.

Keep this package dependency-light so orchestration, data, risk and reporting
modules can import shared statuses without circular imports.
"""

from .scan_status import (
    AdvancedLayerStatus,
    SafetyStatus,
    ScanHealthStatus,
    SideEffectStatus,
    TradingCoreStatus,
)
from .decision_envelope import (
    ScanDecisionHealthEnvelope,
    TradingCoreDecisionEnvelope,
    build_decision_health_envelope,
    apply_decision_health_envelope,
)

__all__ = [
    "AdvancedLayerStatus",
    "SafetyStatus",
    "ScanHealthStatus",
    "SideEffectStatus",
    "TradingCoreStatus",
    "TradingCoreDecisionEnvelope",
    "ScanDecisionHealthEnvelope",
    "build_decision_health_envelope",
    "apply_decision_health_envelope",
]
