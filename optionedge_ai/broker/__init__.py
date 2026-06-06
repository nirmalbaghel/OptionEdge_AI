"""Broker package for OptionEdge_AI.

This package is intentionally import-safe: importing it performs no broker calls,
opens no sockets, and places no orders. Runtime actions are coordinated by
explicit orchestrators/controllers.
"""

from .symbol_resolution_preview import BrokerSymbolResolutionPreview, BrokerSymbolResolutionPreviewService, PreviewLeg

__all__ = [
    "BrokerSymbolResolutionPreview",
    "BrokerSymbolResolutionPreviewService",
    "PreviewLeg",
]
