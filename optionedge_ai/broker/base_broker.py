from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any, Dict, List
from optionedge_ai.contracts.models import ExecutionPlan

class BaseBroker(ABC):
    @abstractmethod
    def place_order_plan(self, plan: ExecutionPlan) -> Dict[str, Any]: ...
    @abstractmethod
    def positions(self) -> List[Dict[str, Any]]: ...
    @abstractmethod
    def margins(self) -> Dict[str, Any]: ...

    def ltp(self, symbols: List[str]) -> Dict[str, float]:
        """Optional latest-price lookup for MTM. Implementations may return empty dict."""
        return {}
