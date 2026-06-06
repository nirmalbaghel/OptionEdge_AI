from __future__ import annotations
import csv
from pathlib import Path
from statistics import median
from typing import List, Any
from .models import IVRankPercentileSnapshot


class IVRankPercentileEngine:
    def __init__(self, history_path: str = "data/logs/volatility_intelligence", min_samples: int = 20) -> None:
        self.history_path = Path(history_path)
        self.min_samples = int(min_samples or 20)

    def evaluate(self, instrument: str, current_iv: float) -> IVRankPercentileSnapshot:
        vals = self._load_history(instrument)
        warnings = []
        cur = float(current_iv or 0.0)
        if cur <= 0:
            return IVRankPercentileSnapshot(instrument, cur, len(vals), 0.0, 0.0, 0.0, 0.0, 0.0, "NO_CURRENT_IV", ["CURRENT_IV_UNAVAILABLE"])
        pool = vals + [cur]
        mn, mx = min(pool), max(pool)
        rank = 50.0 if mx == mn else (cur - mn) / (mx - mn) * 100.0
        pct = sum(1 for v in pool if v <= cur) / len(pool) * 100.0
        if len(vals) < self.min_samples:
            warnings.append(f"LOW_IV_HISTORY_SAMPLE:{len(vals)}<{self.min_samples}")
        status = "HIGH_IV" if pct >= 75 else "LOW_IV" if pct <= 25 else "NORMAL_IV"
        return IVRankPercentileSnapshot(instrument, round(cur, 6), len(vals), round(rank, 2), round(pct, 2), round(mn, 6), round(mx, 6), round(median(pool), 6), status, warnings)

    def _load_history(self, instrument: str) -> List[float]:
        if not self.history_path.exists():
            return []
        vals: List[float] = []
        for p in sorted(self.history_path.glob("*.csv"))[-20:]:
            try:
                with p.open("r", encoding="utf-8", newline="") as f:
                    for row in csv.DictReader(f):
                        if str(row.get("instrument", "")).upper() != str(instrument).upper():
                            continue
                        v = row.get("atm_iv") or row.get("implied_vol")
                        try:
                            x = float(v or 0.0)
                            if 0 < x < 3.5:
                                vals.append(x)
                        except Exception:
                            pass
            except Exception:
                continue
        return vals[-500:]
