from __future__ import annotations

from abc import ABC, abstractmethod
from .wallet_snapshot import WalletSnapshot


class WalletProviderInterface(ABC):
    @abstractmethod
    def get_wallet_snapshot(self) -> WalletSnapshot:
        raise NotImplementedError
