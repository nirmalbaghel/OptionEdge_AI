from .scan_models import Candle, ScanSignal, ScanSnapshot, ScanDirection, ScanSignalType
from .multi_timeframe_scanner import MultiTimeframeScanner
from .market_scanner_engine import MarketScannerEngine

# backward-compatible names used by older v11.9 scaffolding
ScannerSignal = ScanSignal
ScannerReport = ScanSnapshot
OpportunityType = ScanSignalType

__all__ = [
    'Candle','ScanSignal','ScanSnapshot','ScanDirection','ScanSignalType',
    'ScannerSignal','ScannerReport','OpportunityType','MultiTimeframeScanner','MarketScannerEngine'
]

from .strategy_workbench import ScannerStrategyWorkbench, PrebuiltScannerLibrary
