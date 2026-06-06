from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from optionedge_ai.config.settings import Settings
from optionedge_ai.logging_store.log_router import LogRouter
from optionedge_ai.unified_truth.unified_config_snapshot_truth import UnifiedConfigSnapshotAuthority, CONFIG_SNAPSHOT_TRUTH_LAYER
from optionedge_ai.unified_truth.unified_truth_hub import UnifiedTruthHub
from optionedge_ai.unified_truth.unified_truth_enforcement import DEFAULT_PRE_ORDER_REQUIRED_LAYERS, ALLOW_STATUSES, BLOCK_STATUSES, WARN_STATUSES


@dataclass
class DummyDecision:
    instrument: str = "BANKNIFTY"
    symbol: str = "BANKNIFTY"
    decision_id: str = "DEC-CFG-1"
    snapshot_id: str = "SNAP-CFG-1"
    signal_id: str = "SIG-CFG-1"
    trade_id: str = "NO_TRADE"
    final_score: float = 88.0
    reasons: list[str] = field(default_factory=lambda: ["Config snapshot test decision"])
    execution_plan: object | None = None


def _settings() -> Settings:
    return Settings({
        "mode": {"default": "PAPER"},
        "trading": {"mode": "PAPER"},
        "risk_reward": {
            "minimum_rr": 1.2,
            "preferred_rr": 1.5,
            "reject_below_rr": 1.0,
            "min_probability_of_profit": 0.45,
        },
        "risk": {"max_daily_loss": -1500, "max_trade_risk_pct": 1.0},
        "capital": {"max_capital_per_trade": 50000, "available_capital": 200000},
        "options_intelligence": {"min_rows_for_full_view": 9, "strike_depth_each_side": 8, "allow_partial_chain": False},
        "unified_truth": {"enabled": True, "fail_closed": True, "min_score": 85.0, "require_data_truth_for_execution": True, "require_option_chain_for_options": True},
        "notifications": {"enabled": True, "telegram": {"enabled": True, "bot_token": "SECRET", "chat_id": "12345"}},
        "kill_switch": {"enabled": True, "active": False},
        "strategies": {"enabled": ["bull_call_spread"], "disabled": ["naked_buying"]},
    }, path="config/app_config.yaml")


def test_config_snapshot_authority_freezes_material_decision_config_without_secrets():
    auth = UnifiedConfigSnapshotAuthority(_settings())
    result = auth.evaluate_record("decisions", {"decision_id": "D1", "instrument": "BANKNIFTY", "mode": "PAPER"})
    assert result.truth_layer == CONFIG_SNAPSHOT_TRUTH_LAYER
    assert result.config_snapshot_status == "CONFIG_SNAPSHOT_LOCKED"
    assert result.config_snapshot_action == "ALLOW"
    assert result.config_snapshot_hash
    assert result.rr_minimum == "1.2"
    assert result.kill_switch_status == "False"
    assert result.strategy_enabled_count == 1
    assert result.strategy_disabled_count == 1
    assert "SECRET" not in result.config_snapshot_hash
    assert result.missing_required_config_keys == ""


def test_unified_truth_hub_publishes_config_snapshot_layer():
    hub = UnifiedTruthHub(_settings())
    rows = hub.build_truth_rows(decision=DummyDecision(), stage="POST_DECISION", mode="PAPER")
    config_rows = [row for category, row in rows if category == "unified_config_snapshot_truth"]
    assert config_rows, [category for category, _ in rows]
    row = config_rows[0]
    assert row["layer"] == "CONFIG_SNAPSHOT_TRUTH"
    assert row["status"] == "CONFIG_SNAPSHOT_LOCKED"
    assert row["diagnostics.rr_minimum"] == "1.2"
    assert row["diagnostics.config_snapshot_hash"]


def test_log_router_stamps_and_mirrors_config_snapshot_truth(tmp_path: Path):
    router = LogRouter("CSV", str(tmp_path))
    router.config_snapshot_authority = UnifiedConfigSnapshotAuthority(_settings())
    router.log("decisions", {"decision_id": "D2", "snapshot_id": "S2", "trade_id": "NO_TRADE", "instrument": "NIFTY", "mode": "PAPER"})
    config_files = list((tmp_path / "unified_config_snapshot_truth").glob("*.csv"))
    assert config_files
    text = config_files[0].read_text(encoding="utf-8")
    assert "CONFIG_SNAPSHOT_LOCKED" in text
    assert "CFG-" in text


def test_hard_enforcement_knows_config_snapshot_truth_contract():
    assert "CONFIG_SNAPSHOT_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    assert "CONFIG_SNAPSHOT_LOCKED" in ALLOW_STATUSES
    assert "CONFIG_SNAPSHOT_MISSING_REQUIRED" in BLOCK_STATUSES
    assert "CONFIG_SNAPSHOT_PARTIAL" in WARN_STATUSES
