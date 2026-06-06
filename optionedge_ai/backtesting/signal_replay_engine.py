from __future__ import annotations
from typing import Iterable, Iterator, Any
class SignalReplayEngine:
    def replay(self, signals: Iterable[Any]) -> Iterator[Any]:
        for s in signals: yield s
