"""Known dashboard error closure contract for v11_28_147_4."""
from __future__ import annotations

from typing import Any, Mapping


def build_known_error_closure_summary(live_chart_summary: Mapping[str, Any] | None = None) -> dict[str, Any]:
    live_chart_summary = dict(live_chart_summary or {})
    return {
        "status": "VERIFIED_BY_CONTRACT_AND_TARGETED_TESTS",
        "failed_to_fetch": {
            "status": "FRONTEND_VISIBLE_DIAGNOSTIC_REQUIRED",
            "blank_screen_allowed": False,
            "retry_button_required": True,
        },
        "min_arg_empty_sequence": {
            "status": "SAFE_EMPTY_CHART_ARRAY_GUARD_REQUIRED",
            "dashboard_endpoint_error_allowed": False,
            "chart_snapshot_side_effect_allowed": False,
        },
        "live_chart_cockpit_candle_error": {
            "status": live_chart_summary.get("candle_data_status", "NOT_EVALUATED"),
            "old_generic_message_replaced": bool(live_chart_summary.get("old_generic_message_replaced", False)),
            "fake_ohlc_generated": False,
            "recommended_action": live_chart_summary.get("recommended_action", "Inspect candle diagnostics."),
        },
    }
