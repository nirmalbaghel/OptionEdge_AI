from __future__ import annotations

from datetime import datetime, time


class TimeOfDayClassifier:
    def segment(self, now: datetime | None = None) -> str:
        now = now or datetime.now()
        t = now.time()
        if time(9, 15) <= t < time(9, 25):
            return "OPENING_NOISE"
        if time(9, 25) <= t < time(11, 0):
            return "TREND_DISCOVERY"
        if time(11, 0) <= t < time(13, 30):
            return "LUNCH_CHOP"
        if time(13, 30) <= t < time(14, 45):
            return "SECOND_MOVE"
        if time(14, 45) <= t < time(15, 25):
            return "CLOSING_GAMMA"
        return "OUT_OF_MARKET"

    def trade_allowed(self, segment: str) -> tuple[bool, str]:
        if segment in {"OUT_OF_MARKET", "OPENING_NOISE"}:
            return False, f"Trading blocked in {segment} segment"
        return True, f"Time segment approved: {segment}"
