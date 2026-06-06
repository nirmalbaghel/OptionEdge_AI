from __future__ import annotations
from typing import Iterable, Iterator, Any
class CandleReplayEngine:
    def replay(self, candles: Iterable[Any]) -> Iterator[Any]:
        for c in candles: yield c
