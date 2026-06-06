from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional

from optionedge_ai.contracts.models import ChartIntelligenceSnapshot, ChartPatternSignal


@dataclass(frozen=True)
class PatternSignalEnvelope:
    """Audit-friendly wrapper around raw chart pattern signals."""

    schema_version: str
    generated_at: str
    instrument: str
    primary_direction: str
    chart_score: float
    confidence: float
    approved: bool
    invalidation_level: Optional[float]
    target_level: Optional[float]
    signals: List[Dict[str, Any]] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)


class ChartPatternSignalMapper:
    """Convert chart intelligence snapshots into compact log/replay payloads."""

    SCHEMA_VERSION = "7.1.0"

    def envelope(self, snapshot: ChartIntelligenceSnapshot) -> PatternSignalEnvelope:
        return PatternSignalEnvelope(
            schema_version=self.SCHEMA_VERSION,
            generated_at=datetime.now().isoformat(),
            instrument=snapshot.instrument,
            primary_direction=snapshot.final_direction,
            chart_score=float(snapshot.chart_score),
            confidence=float(snapshot.confidence),
            approved=bool(snapshot.approved),
            invalidation_level=snapshot.invalidation_level,
            target_level=snapshot.target_level,
            signals=[self.signal_to_dict(s) for s in snapshot.signals],
            warnings=list(snapshot.warnings),
            reasons=list(snapshot.reasons),
        )

    def signal_to_dict(self, signal: ChartPatternSignal) -> Dict[str, Any]:
        return {
            "pattern_name": signal.pattern_name,
            "pattern_group": signal.pattern_group,
            "timeframe": signal.timeframe,
            "direction": signal.direction,
            "confidence": float(signal.confidence),
            "trigger_level": signal.trigger_level,
            "invalidation_level": signal.invalidation_level,
            "target_level": signal.target_level,
            "volume_confirmed": bool(signal.volume_confirmed),
            "vwap_confirmed": bool(signal.vwap_confirmed),
            "reasons": list(signal.reasons),
            "metadata": dict(signal.metadata),
        }


__all__ = ["ChartPatternSignal", "ChartIntelligenceSnapshot", "ChartPatternSignalMapper", "PatternSignalEnvelope"]
