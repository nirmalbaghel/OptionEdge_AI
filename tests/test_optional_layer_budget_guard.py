from types import SimpleNamespace

from optionedge_ai.orchestration.decision_pipeline import DecisionPipeline


class _Settings:
    def __init__(self, data):
        self.data = data

    def get(self, dotted, default=None):
        cur = self.data
        for part in dotted.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur


class _Deadline:
    def __init__(self, remaining_ms):
        self._remaining_ms = remaining_ms

    def remaining_ms(self):
        return self._remaining_ms


def _pipeline(settings=None):
    pipe = object.__new__(DecisionPipeline)
    pipe.settings = _Settings(
        settings
        or {
            "runtime": {"advanced_layers_non_blocking": True},
            "performance": {
                "market_fast_mode": True,
                "optional_layer_budget_guard_enabled": True,
                "optional_layer_min_remaining_ms": {
                    "event_context": 2600,
                    "professional_context": 1700,
                    "market_prediction": 1400,
                },
            },
            "greeks": {"fallback_iv": 0.18},
        }
    )
    return pipe


def test_optional_layer_budget_guard_skips_low_remaining_budget():
    pipe = _pipeline()

    should_skip, metadata = pipe._optional_layer_budget_skip("event_context", _Deadline(1200))

    assert should_skip is True
    assert metadata["skip_reason"] == "LOW_SCAN_BUDGET"
    assert metadata["remaining_ms"] == 1200
    assert metadata["min_remaining_ms"] == 2600


def test_optional_layer_budget_guard_allows_sufficient_budget():
    pipe = _pipeline()

    should_skip, metadata = pipe._optional_layer_budget_skip("market_prediction", _Deadline(2400))

    assert should_skip is False
    assert metadata == {}


def test_optional_layer_budget_guard_respects_nonblocking_switch():
    pipe = _pipeline(
        {
            "runtime": {"advanced_layers_non_blocking": False},
            "performance": {
                "market_fast_mode": True,
                "optional_layer_budget_guard_enabled": True,
                "optional_layer_min_remaining_ms": {"event_context": 2600},
            },
            "greeks": {"fallback_iv": 0.18},
        }
    )

    should_skip, metadata = pipe._optional_layer_budget_skip("event_context", _Deadline(100))

    assert should_skip is False
    assert metadata == {}


def test_strategy_fast_prefilter_uses_configured_executable_universe():
    pipe = _pipeline(
        {
            "performance": {"market_fast_mode": True, "market_fast_max_strategy_profiles": 7},
            "strategy": {
                "executable": {"enabled": ["bull_call_spread", "iron_fly"]},
                "research_only": ["iron_fly"],
            },
        }
    )
    profiles = [
        SimpleNamespace(name="bull_call_spread"),
        SimpleNamespace(name="iron_fly"),
        SimpleNamespace(name="ratio_spread"),
    ]

    executable, skipped = pipe._fast_executable_strategy_profiles(profiles, "PAPER")

    assert [p.name for p in executable] == ["bull_call_spread"]
    assert "iron_fly" in skipped
    assert "ratio_spread" in skipped


def test_strategy_low_budget_cap_preserves_small_tradeable_universe():
    pipe = _pipeline(
        {
            "performance": {
                "market_fast_mode": True,
                "strategy_score_min_remaining_ms": 1200,
                "market_fast_strategy_low_budget_cap": 2,
            }
        }
    )
    profiles = [SimpleNamespace(name=f"strategy_{idx}") for idx in range(5)]

    kept, skipped, metadata = pipe._budget_cap_strategy_profiles(profiles, _Deadline(300))

    assert [p.name for p in kept] == ["strategy_0", "strategy_1"]
    assert len(skipped) == 3
    assert metadata["reason"] == "LOW_SCAN_BUDGET_PROFILE_CAP"
    assert metadata["remaining_ms"] == 300
    assert metadata["cap"] == 2


def test_low_budget_fallbacks_are_neutral_not_trade_blocking():
    pipe = _pipeline()
    market = SimpleNamespace(spot_price=22500.0, future_price=22510.0)
    reason = "EVENT_CONTEXT_SKIPPED_LOW_SCAN_BUDGET remaining_ms=1200.0 min_remaining_ms=2600.0"
    metadata = {"reason": reason, "remaining_ms": 1200.0, "min_remaining_ms": 2600.0}

    greeks = pipe._neutral_greeks_surface("NIFTY", market, reason)
    news = pipe._neutral_event_context(reason)
    volatility = pipe._neutral_volatility_report("NIFTY", market, reason, metadata)
    chart = pipe._neutral_chart_snapshot("NIFTY", reason, metadata)
    professional = pipe._neutral_professional_context("NIFTY", market, reason, metadata)
    prediction = pipe._neutral_market_prediction_report("NIFTY", reason, metadata)

    assert greeks.quality_score == 50.0
    assert news.high_impact_nearby is False
    assert news.event_score == 50.0
    assert volatility.approved is True
    assert volatility.status == "DEGRADED_LOW_SCAN_BUDGET"
    assert chart.approved is True
    assert chart.chart_score == 50.0
    assert professional.permission == "ALLOW"
    assert professional.metadata["missing_context"] == []
    assert professional.global_context.global_risk_score == 50.0
    assert prediction.trade_permission_impact == "NEUTRAL"
    assert prediction.no_trade_risk == "UNKNOWN"
    assert prediction.to_dict()["metadata"]["skipped"] is True
