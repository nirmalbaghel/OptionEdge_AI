from __future__ import annotations

from enum import Enum


class _StrEnum(str, Enum):
    """Python-version-safe string enum.

    We intentionally avoid enum.StrEnum so the project remains compatible with
    Python 3.10/3.11 environments used by many trading desktops.
    """

    def __str__(self) -> str:  # pragma: no cover - tiny convenience
        return str(self.value)


class TradingCoreStatus(_StrEnum):
    TRADING_CORE_OK = "TRADING_CORE_OK"
    TRADING_CORE_BLOCKED = "TRADING_CORE_BLOCKED"
    TRADING_CORE_TIMEOUT = "TRADING_CORE_TIMEOUT"


class SafetyStatus(_StrEnum):
    PASSED = "PASSED"
    SAFETY_BLOCKED = "SAFETY_BLOCKED"
    SYSTEM_READINESS_FAILURE = "SYSTEM_READINESS_FAILURE"
    DATA_READINESS_FAILURE = "DATA_READINESS_FAILURE"
    NOT_EVALUATED = "NOT_EVALUATED"


class AdvancedLayerStatus(_StrEnum):
    USED = "USED"
    BACKGROUND_PENDING = "BACKGROUND_PENDING"
    NOT_READY_SKIPPED = "NOT_READY_SKIPPED"
    ADVANCED_LAYER_SKIPPED = "ADVANCED_LAYER_SKIPPED"
    ADVANCED_LAYER_FAILED_NON_BLOCKING = "ADVANCED_LAYER_FAILED_NON_BLOCKING"


class SideEffectStatus(_StrEnum):
    QUEUED = "QUEUED"
    SIDE_EFFECT_DELAYED = "SIDE_EFFECT_DELAYED"
    SIDE_EFFECT_FAILED_NON_BLOCKING = "SIDE_EFFECT_FAILED_NON_BLOCKING"
    NOT_REQUIRED = "NOT_REQUIRED"


class ScanHealthStatus(_StrEnum):
    OK = "OK"
    SLOW = "SLOW"
    BREACHED = "BREACHED"
    FAILED_PIPELINE_EXCEPTION = "FAILED_PIPELINE_EXCEPTION"
