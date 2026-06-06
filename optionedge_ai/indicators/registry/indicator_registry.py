from __future__ import annotations
from typing import Dict, Iterable, List, Optional
from .indicator_contract import Indicator


class IndicatorRegistry:
    def __init__(self):
        self._items: Dict[str, Indicator] = {}

    def register(self, indicator: Indicator, replace: bool = True) -> None:
        name = getattr(indicator, "name", indicator.__class__.__name__).lower()
        if not replace and name in self._items:
            raise ValueError(f"Indicator already registered: {name}")
        self._items[name] = indicator

    def get(self, name: str) -> Optional[Indicator]:
        return self._items.get(name.lower())

    def all(self) -> List[Indicator]:
        return list(self._items.values())

    def enabled(self, names: Optional[Iterable[str]] = None) -> List[Indicator]:
        if not names:
            return self.all()
        return [self._items[n.lower()] for n in names if n.lower() in self._items]
