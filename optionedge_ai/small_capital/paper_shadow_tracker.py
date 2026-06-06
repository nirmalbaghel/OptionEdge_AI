from __future__ import annotations
import csv
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict


class SmallCapitalPaperShadowTracker:
    """Append-only tracker for C-grade PAPER_ONLY opportunities.

    It allows future validation without allowing weak C-grade opportunities into
    unrestricted live execution.
    """

    def __init__(self, base_path: str | Path = "data/logs/small_capital_shadow") -> None:
        self.base_path = Path(base_path)

    def record(self, decision: Dict[str, Any]) -> None:
        self.base_path.mkdir(parents=True, exist_ok=True)
        path = self.base_path / f"small_capital_shadow_{date.today().isoformat()}.csv"
        row = {"logged_at": datetime.now().isoformat(timespec="seconds"), **decision}
        exists = path.exists()
        with path.open("a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=sorted(row.keys()))
            if not exists:
                writer.writeheader()
            writer.writerow(row)
