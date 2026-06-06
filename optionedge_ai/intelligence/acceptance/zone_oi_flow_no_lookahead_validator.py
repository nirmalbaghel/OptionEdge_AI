from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class NoLookaheadValidationResult:
    status: str
    checked_rows: int
    violations: list[dict[str, Any]] = field(default_factory=list)
    explanation: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ZoneOIFlowNoLookaheadValidator:
    def validate(self, replay_rows: list[dict[str, Any]]) -> NoLookaheadValidationResult:
        violations: list[dict[str, Any]] = []
        for idx, row in enumerate(replay_rows or []):
            candle_time = row.get("candle_time")
            source_time = row.get("no_lookahead_source_time")
            if candle_time != source_time:
                violations.append({"row": idx, "candle_time": candle_time, "no_lookahead_source_time": source_time})
        status = "PASS" if not violations else "FAIL"
        explanation = ["Replay no-lookahead source time equals candle time"] if status == "PASS" else ["Replay contains future/incorrect source timestamp"]
        return NoLookaheadValidationResult(status=status, checked_rows=len(replay_rows or []), violations=violations, explanation=explanation)
