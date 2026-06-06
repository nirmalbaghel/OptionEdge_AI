from __future__ import annotations
from datetime import datetime, date, time, timedelta
from typing import Iterable, Set

class MarketCalendar:
    """NSE market-hours aware expiry time helper.

    This is deterministic and configurable. Holidays can be injected from config later;
    by default it handles weekends and NSE standard 15:30 expiry close.
    """
    def __init__(self, holidays: Iterable[str] | None=None, market_close: time=time(15,30)):
        self.holidays: Set[date]=set()
        for h in holidays or []:
            try: self.holidays.add(datetime.fromisoformat(str(h)[:10]).date())
            except Exception: pass
        self.market_close=market_close
    def expiry_datetime(self, expiry: str | date | datetime) -> datetime:
        if isinstance(expiry, datetime): d=expiry.date()
        elif isinstance(expiry, date): d=expiry
        else:
            try: d=datetime.fromisoformat(str(expiry)[:10]).date()
            except Exception: d=datetime.now().date()+timedelta(days=3)
        while d.weekday()>=5 or d in self.holidays:
            d-=timedelta(days=1)
        return datetime.combine(d, self.market_close)
    def year_fraction_to_expiry(self, expiry: str | date | datetime, now: datetime | None=None) -> float:
        now=now or datetime.now(); exp=self.expiry_datetime(expiry)
        seconds=max(60.0,(exp-now).total_seconds())
        return seconds/(365.0*24*3600)
