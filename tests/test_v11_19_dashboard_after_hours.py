from optionedge_ai.runtime.market_hours_guard import MarketHoursGuard

class S:
    def __init__(self, cfg): self.cfg = cfg
    def get(self, key, default=None):
        cur = self.cfg
        for part in key.split('.'):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

def test_dashboard_allowed_after_hours_even_when_scans_blocked():
    g = MarketHoursGuard(S({"runtime": {
        "market_open_time": "09:15",
        "market_close_time": "15:30",
        "allow_dashboard_after_hours": True,
        "block_scans_outside_market_hours": True,
        "enforce_market_hours": True,
    }}))
    from datetime import datetime
    st = g.status(datetime(2026, 5, 21, 16, 30))
    assert st.trading_scan_allowed is False
    assert st.dashboard_allowed is True
    assert st.reason == "MARKET_CLOSED"
