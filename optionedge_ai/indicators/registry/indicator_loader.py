from __future__ import annotations
from typing import Any, Dict, Iterable, List, Optional

from .indicator_registry import IndicatorRegistry
from optionedge_ai.indicators.builtins.rsi_indicator import RSIIndicator
from optionedge_ai.indicators.builtins.macd_indicator import MACDIndicator
from optionedge_ai.indicators.builtins.ema_indicator import EMAIndicator
from optionedge_ai.indicators.builtins.vwap_indicator import VWAPIndicator
from optionedge_ai.indicators.builtins.bollinger_band_indicator import BollingerBandIndicator
from optionedge_ai.indicators.builtins.supertrend_indicator import SupertrendIndicator
from optionedge_ai.indicators.alpha_pro.alpha_pro_indicator import AlphaProIndicator


class IndicatorLoader:
    def __init__(self, config: Optional[Dict[str, Any]] = None):
        self.config = config or {}

    def load(self) -> IndicatorRegistry:
        registry = IndicatorRegistry()
        builtins = [RSIIndicator(), MACDIndicator(), EMAIndicator(), VWAPIndicator(), BollingerBandIndicator(), SupertrendIndicator(), AlphaProIndicator()]
        enabled = set(str(x).lower() for x in self.config.get("enabled", [])) if self.config.get("enabled") else None
        for ind in builtins:
            if enabled is None or ind.name.lower() in enabled:
                registry.register(ind)
        return registry
