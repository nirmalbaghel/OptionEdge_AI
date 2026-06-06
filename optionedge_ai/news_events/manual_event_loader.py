from __future__ import annotations
import csv
from datetime import datetime, timedelta
from pathlib import Path
from typing import List, Dict, Any
from optionedge_ai.contracts.models import NewsEventSnapshot

class ManualEventLoader:
    """Manual CSV event calendar.

    External API clients can be added later; this keeps the system usable immediately
    and replay-friendly.
    """
    def __init__(self, path: str, before_min: int = 30, after_min: int = 20):
        self.path = Path(path)
        self.before = timedelta(minutes=before_min)
        self.after = timedelta(minutes=after_min)

    def scan(self, now: datetime | None = None) -> NewsEventSnapshot:
        now = now or datetime.now()
        active: List[Dict[str, Any]] = []
        if self.path.exists():
            with self.path.open('r', encoding='utf-8') as f:
                for row in csv.DictReader(f):
                    try:
                        t = datetime.fromisoformat(f"{row['date']}T{row['time']}:00")
                    except Exception:
                        continue
                    if t - self.before <= now <= t + self.after:
                        active.append(row)
        high = any(str(e.get('impact','')).upper() == 'HIGH' for e in active)
        score = 20.0 if high else (55.0 if active else 85.0)
        return NewsEventSnapshot(timestamp=now, high_impact_nearby=high, event_score=score, active_events=active)
