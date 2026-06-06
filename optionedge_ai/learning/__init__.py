"""Learning package for OptionEdge_AI.

This package is intentionally import-safe: importing it performs no broker calls,
opens no sockets, and places no orders. Runtime actions are coordinated by
explicit orchestrators/controllers.
"""

__all__: list[str] = []
from .controlled_learning_engine import ControlledLearningEngine
