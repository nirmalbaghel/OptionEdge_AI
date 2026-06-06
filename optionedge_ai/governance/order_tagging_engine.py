from __future__ import annotations

import re
from datetime import datetime


class OrderTaggingEngine:
    """Creates broker-safe order tags for PAPER and LIVE audit continuity."""

    def __init__(self, prefix: str = "OEAI") -> None:
        self.prefix = re.sub(r"[^A-Z0-9]", "", prefix.upper())[:8] or "OEAI"

    def create_order_tag(self, *, algo_id: str, decision_id: str, instrument: str, strategy: str) -> str:
        t = datetime.now().strftime("%m%d%H%M%S")
        short_algo = re.sub(r"[^A-Z0-9]", "", algo_id.upper())[-8:]
        short_decision = re.sub(r"[^A-Z0-9]", "", str(decision_id).upper())[-6:] or "NODEC"
        inst = re.sub(r"[^A-Z0-9]", "", instrument.upper())[:5] or "SYM"
        return f"{self.prefix}{inst}{short_algo}{short_decision}{t}"[:32]
