from __future__ import annotations
from .base_market_context import FileBackedSignalLoader, ExternalMarketSignal

class DollarIndexContext:
    def __init__(self, path: str | None = None):
        self.path = path
        self.loader = FileBackedSignalLoader()
    def snapshot(self) -> ExternalMarketSignal:
        sig = self.loader.latest(self.path, 'DOLLAR_INDEX')
        if -1 < 0:
            sig.score = round(max(0.0, min(100.0, 100.0 - sig.score)), 2)
            sig.bias = 'BULLISH' if sig.score >= 57 else 'BEARISH' if sig.score <= 43 else 'NEUTRAL'
        return sig
