from __future__ import annotations
from dataclasses import dataclass, asdict, field
from datetime import datetime
from typing import Any, Dict

@dataclass(frozen=True)
class ChartSnapshotResult:
    status: str
    symbol: str
    image_path: str = ""
    reason: str = ""
    rows_used: int = 0
    support: float = 0.0
    resistance: float = 0.0
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    metadata: Dict[str, Any] = field(default_factory=dict)
    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
