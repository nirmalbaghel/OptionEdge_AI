from .indicator_contract import IndicatorSignal, Indicator
from .indicator_registry import IndicatorRegistry
from .indicator_loader import IndicatorLoader

# backward compatibility with earlier v11.9 names
IndicatorResult = IndicatorSignal
IndicatorInput = dict
IndicatorContract = Indicator

__all__ = ['IndicatorSignal','Indicator','IndicatorRegistry','IndicatorLoader','IndicatorResult','IndicatorInput','IndicatorContract']
