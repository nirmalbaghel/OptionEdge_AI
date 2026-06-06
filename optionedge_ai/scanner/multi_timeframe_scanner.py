from __future__ import annotations

from collections import Counter
from typing import Any, Dict, Iterable, List, Optional
from .scan_models import ScanSignal, ScanSnapshot
from .trend_strength_detector import TrendStrengthDetector
from .breakout_retest_scanner import BreakoutRetestScanner
from .volume_spike_detector import VolumeSpikeDetector
from .gap_orb_cpr_scanner import GapOrbCprScanner


class MultiTimeframeScanner:
    """Runs scanners across MTF candles and creates one reconciled snapshot."""

    def __init__(self, timeframes: Optional[List[str]] = None):
        self.timeframes = timeframes or ["5m", "15m", "30m", "1h", "1d"]
        self.trend = TrendStrengthDetector()
        self.breakout = BreakoutRetestScanner()
        self.volume = VolumeSpikeDetector()
        self.gap = GapOrbCprScanner()

    def scan(self, instrument: str, candles_by_tf: Dict[str, Iterable[Any]], previous_day: Optional[dict] = None, mode: str = "PAPER") -> ScanSnapshot:
        snapshot = ScanSnapshot(instrument=instrument, mode=mode)
        for tf in self.timeframes:
            candles = list(candles_by_tf.get(tf, []) or [])
            if not candles:
                continue
            for detector in (self.trend, self.breakout, self.volume):
                try:
                    snapshot.add(detector.detect(instrument, tf, candles))
                except Exception as exc:
                    snapshot.risk_flags.append(f"{tf}:{detector.__class__.__name__}_ERROR:{exc}")
            if tf in {"1m", "3m", "5m", "15m"}:
                try:
                    snapshot.add(self.gap.scan(instrument, tf, candles, previous_day=previous_day))
                except Exception as exc:
                    snapshot.risk_flags.append(f"{tf}:GapOrbCprScanner_ERROR:{exc}")
        directions = Counter(s.direction for s in snapshot.signals)
        snapshot.metadata["timeframes_scanned"] = [tf for tf in self.timeframes if tf in candles_by_tf]
        snapshot.metadata["direction_counts"] = dict(directions)
        return snapshot.finalize()
