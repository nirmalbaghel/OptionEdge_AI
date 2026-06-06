from __future__ import annotations

from pathlib import Path

from optionedge_ai.data.subscription_planner import SubscriptionMode, SubscriptionPlanner


def test_subscription_planner_keeps_selected_legs_full_and_downgrades_far_strikes() -> None:
    planner = SubscriptionPlanner(max_full_depth_tokens=3, max_total_tokens=20, max_full_depth_atm_distance=2)
    rows = [
        {"instrument_token": 1, "atm_distance": 0, "selected_leg": True},
        {"instrument_token": 2, "atm_distance": 1},
        {"instrument_token": 3, "atm_distance": 2},
        {"instrument_token": 4, "atm_distance": 8},
        {"instrument_token": 5, "atm_distance": 12},
    ]
    plan = planner.build(rows)
    assert 1 in plan.full_tokens
    assert set(plan.full_tokens) == {1, 2, 3}
    assert set(plan.quote_tokens) == {4, 5}
    assert plan.full_depth_overload_blocked is True
    assert "FAR_STRIKE_FULL_DEPTH_OVERLOAD_BLOCKED" in plan.reason_codes


def test_subscription_planner_applies_total_cap_and_can_use_ltp_for_far_tokens() -> None:
    planner = SubscriptionPlanner(max_full_depth_tokens=2, max_total_tokens=3, max_full_depth_atm_distance=0, far_token_mode=SubscriptionMode.LTP)
    plan = planner.build([
        {"instrument_token": 10, "atm_distance": 0},
        {"instrument_token": 11, "atm_distance": 0},
        {"instrument_token": 12, "atm_distance": 5},
        {"instrument_token": 13, "atm_distance": 9},
    ])
    assert set(plan.full_tokens) == {10, 11}
    assert set(plan.ltp_tokens) == {12}
    assert set(plan.rejected_tokens) == {13}
    assert plan.readiness_state == "DEGRADED"
    assert "TOTAL_SUBSCRIPTION_CAP_APPLIED" in plan.reason_codes


def test_websocket_feed_start_path_uses_subscription_planner_not_all_full_mode() -> None:
    text = Path("optionedge_ai/data/websocket_feed.py").read_text(encoding="utf-8")
    assert "self.subscription_planner.build(instrument_tokens)" in text
    assert "ws.set_mode(ws.MODE_FULL, list(plan.full_tokens))" in text
    assert "ws.set_mode(ws.MODE_QUOTE, list(plan.quote_tokens))" in text
    assert "ws.set_mode(ws.MODE_FULL, tokens)" not in text
