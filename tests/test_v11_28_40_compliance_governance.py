from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from optionedge_ai.config.settings import Settings
from optionedge_ai.governance import ComplianceGovernanceEngine, DecisionSnapshotHasher, OrderTaggingEngine


@dataclass
class DummyPlan:
    instrument: str = "NIFTY"
    strategy: str = "bull_call_spread"


@dataclass
class DummyCapital:
    approval_id: str = "RISK-1"
    required_capital: float = 1200.0


@dataclass
class DummyDecision:
    decision_id: str = "DEC-123456789"
    market_snapshot_id: str = "SNAP-1"
    instrument: str = "NIFTY"
    selected_strategy: str = "bull_call_spread"
    reasons: list[str] = None
    chart_snapshot: dict = None
    risk_reward: dict = None
    execution_plan: dict = None


def _settings(tmp_path: Path) -> Settings:
    cfg = tmp_path / "app_config.yaml"
    cfg.write_text("execution:\n  mode: PAPER\n", encoding="utf-8")
    return Settings({
        "execution": {"mode": "PAPER"},
        "governance": {
            "enabled": True,
            "config_path": str(cfg),
            "audit_log_path": str(tmp_path / "audit"),
            "order_tag_prefix": "OEAI",
            "system_version": "TEST",
        },
    })


def test_decision_hash_is_stable_for_same_payload():
    h = DecisionSnapshotHasher()
    d = DummyDecision(reasons=["MTF aligned"], chart_snapshot={"score": 80})
    assert h.hash_decision(d) == h.hash_decision(d)
    assert h.hash_decision(d).startswith("DECISION_")


def test_order_tag_is_broker_safe_and_not_too_long():
    tag = OrderTaggingEngine("OEAI").create_order_tag(algo_id="ALGO_ABCDEF123456", decision_id="DECISION-123456", instrument="BANKNIFTY", strategy="bull_call_spread")
    assert len(tag) <= 32
    assert tag.isalnum()
    assert tag.startswith("OEAIBANKN")


def test_governance_pre_and_post_order_records_are_complete(tmp_path):
    engine = ComplianceGovernanceEngine(_settings(tmp_path))
    decision = DummyDecision(reasons=["MTF aligned", "Risk approved"], chart_snapshot={"score": 80}, risk_reward={"rr": 1.5}, execution_plan={"qty": 65})
    pre = engine.pre_order_record(decision, DummyPlan(), DummyCapital())
    assert pre.strategy_id.startswith("STRAT_")
    assert pre.algo_id.startswith("ALGO_")
    assert pre.config_version.startswith("CFG_")
    assert pre.model_version.startswith("MODEL_") or pre.model_version == "MODEL_RULE_GOVERNED"
    assert pre.decision_snapshot_hash.startswith("DECISION_")
    assert pre.input_market_data_hash.startswith("MARKET_")
    assert pre.risk_approval_id == "RISK-1"
    assert pre.order_tag
    post = engine.post_order_record(decision, {"status": "PAPER_FILLED", "trade_id": "TRD-1"}, pre)
    assert post.stage == "POST_ORDER_AUDIT"
    assert post.order_tag == pre.order_tag
    assert (tmp_path / "audit" / "governance_audit.csv").exists()
