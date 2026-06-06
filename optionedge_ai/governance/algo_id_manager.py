from __future__ import annotations

import hashlib
from typing import Any


class AlgoIdManager:
    """Deterministic strategy/algo identifiers used in audit and broker tags."""

    def __init__(self, system_name: str = "OptionEdge_AI", version: str = "v11_28") -> None:
        self.system_name = system_name
        self.version = version

    def strategy_id(self, strategy: str, instrument: str = "") -> str:
        raw = f"{self.system_name}|{self.version}|{instrument}|{strategy}".upper()
        return "STRAT_" + hashlib.sha1(raw.encode()).hexdigest()[:12].upper()

    def algo_id(self, strategy: str, mode: str = "PAPER", instrument: str = "") -> str:
        raw = f"{self.system_name}|{self.version}|{mode}|{instrument}|{strategy}".upper()
        return "ALGO_" + hashlib.sha1(raw.encode()).hexdigest()[:12].upper()
