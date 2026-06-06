from datetime import datetime
from zoneinfo import ZoneInfo

from optionedge_ai.config.settings import Settings
from optionedge_ai.runtime.market_hours_guard import MarketHoursGuard
from optionedge_ai.notifications.notification_policy import ChannelPolicy
from optionedge_ai.notifications.notification_router import NotificationRouter


def test_market_hours_guard_blocks_after_close():
    settings = Settings({
        "runtime": {
            "market_timezone": "Asia/Kolkata",
            "market_open_time": "09:15",
            "market_close_time": "15:30",
            "enforce_market_hours": True,
            "block_scans_outside_market_hours": True,
            "allow_after_market_analysis": False,
            "allow_dashboard_after_hours": True,
        }
    })
    guard = MarketHoursGuard(settings)
    st = guard.status(datetime(2026, 5, 20, 17, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert st.reason == "MARKET_CLOSED"
    assert st.trading_scan_allowed is False
    assert st.dashboard_allowed is True


def test_market_hours_guard_allows_in_session():
    settings = Settings({"runtime": {"market_timezone": "Asia/Kolkata", "market_open_time": "09:15", "market_close_time": "15:30"}})
    guard = MarketHoursGuard(settings)
    st = guard.status(datetime(2026, 5, 20, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    assert st.trading_scan_allowed is True
    assert st.reason == "MARKET_OPEN"


def test_telegram_test_mode_allows_all_categories_and_info_severity():
    settings = Settings({
        "notifications": {
            "enabled": True,
            "telegram_test_mode": True,
            "telegram": {"enabled": True, "bot_token": "dummy", "chat_id": "123", "min_severity": "DEBUG", "categories": []},
            "console": {"enabled": True, "min_severity": "INFO"},
            "alert_logger": {"enabled": False},
            "rate_limits": {"max_per_minute": 999, "suppress_duplicate_seconds": 0},
        }
    })
    router = NotificationRouter(settings)
    assert isinstance(router.telegram_policy, ChannelPolicy)
    assert router.telegram_policy.allows("INFO", "CHART_INTELLIGENCE")
    assert router.policy.should_deliver("INFO", "ANY_CATEGORY")
