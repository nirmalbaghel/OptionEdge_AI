from __future__ import annotations

from typing import Any

from .broker_wallet_provider import BrokerWalletProvider
from .capital_config import CapitalConfig
from .paper_wallet_provider import PaperWalletProvider
from .wallet_provider_interface import WalletProviderInterface


class WalletProviderResolver:
    def __init__(self, config: CapitalConfig, broker: Any = None, position_tracker: Any = None):
        self.config = config
        self.broker = broker
        self.position_tracker = position_tracker
        self._paper = PaperWalletProvider(config, position_tracker)
        self._broker = BrokerWalletProvider(broker, config, position_tracker)

    def resolve(self, mode: str) -> WalletProviderInterface:
        mode = str(mode or "PAPER").upper()
        if mode in {"LIVE", "RESTRICTED"}:
            return self._broker
        return self._paper

    @property
    def paper_wallet(self) -> PaperWalletProvider:
        return self._paper
