from __future__ import annotations

from pathlib import Path

from optionedge_ai.execution.order_lifecycle_state_machine import OrderLifecycleParityGuard
from optionedge_ai.state_store import (
    BrokerTruthStore,
    IdempotencyStateStore,
    OrderPermissionReadinessBuilder,
    PositionStateStore,
    PreparedStateAssembler,
    RiskStateStore,
    SnapshotReadService,
)


def _market_fragments() -> list[dict[str, object]]:
    return [
        {
            "state_versions": {"quote": "q1"},
            "freshness_ages_ms": {"quote_age_ms": 20.0, "selected_leg_age_ms": 20.0},
            "selected_leg_executable_status": {"status": "EXECUTABLE", "legs": [{"status": "EXECUTABLE"}]},
        },
        {"state_versions": {"option_chain": "oc1"}, "freshness_ages_ms": {"option_chain_age_ms": 30.0}},
        {"state_versions": {"candles": "c1"}, "freshness_ages_ms": {"candle_5m_age_ms": 40.0}, "mtf_readiness": {"status": "READY"}},
        {"state_versions": {"features": "f1"}, "policy_config_model_versions": {"feature_state": "f1"}},
    ]


def _readiness_fragments(symbol: str = "NIFTY") -> list[dict[str, object]]:
    risk = RiskStateStore()
    broker = BrokerTruthStore()
    position = PositionStateStore()
    idem = IdempotencyStateStore()
    risk.publish(symbol=symbol, status="READY", version="risk1", payload={"max_loss_ok": True})
    broker.publish(symbol=symbol, status="SYNCED", version="broker1", payload={"broker_reconciled": True})
    position.publish(symbol=symbol, status="READY", version="pos1", payload={"open_position_count": 0})
    idem.publish(symbol=symbol, status="READY", version="idem1", payload={"idempotency_key": "D1:NIFTY"})
    return [
        risk.prepared_state_fragment(symbol),
        broker.prepared_state_fragment(symbol),
        position.prepared_state_fragment(symbol),
        idem.prepared_state_fragment(symbol),
    ]


def test_execution_readiness_stores_feed_snapshot_risk_broker_position_idempotency() -> None:
    state = PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D1",
        fragments=[*_market_fragments(), *_readiness_fragments()],
    ).prepared_state

    envelope = SnapshotReadService({"NIFTY": state}).read(symbol="NIFTY", decision_id="D1")

    assert envelope.trade_eligible is True
    assert envelope.risk_readiness["status"] == "READY"
    assert envelope.broker_truth_readiness["status"] == "SYNCED"
    assert envelope.idempotency_readiness["status"] == "READY"
    assert envelope.state_versions["position"] == "pos1"


def test_idempotency_state_store_blocks_duplicate_intent_before_order_permission() -> None:
    idem = IdempotencyStateStore()
    idem.publish(
        symbol="NIFTY",
        status="BLOCK",
        version="idem-dup",
        reason_codes=("DUPLICATE_INTENT",),
        payload={"idempotency_key": "DUPLICATE:NIFTY"},
    )
    fragments = [*_market_fragments(), *_readiness_fragments(), idem.prepared_state_fragment("NIFTY")]
    state = PreparedStateAssembler().assemble(symbol="NIFTY", decision_id="D2", fragments=fragments).prepared_state

    envelope = SnapshotReadService({"NIFTY": state}).read(symbol="NIFTY", decision_id="D2")

    assert envelope.trade_eligible is False
    assert "idempotency" in envelope.hard_block_layers
    assert "DUPLICATE_INTENT" in envelope.reason_codes
    assert envelope.analysis_available is True


def test_order_permission_readiness_builder_feeds_same_gates_to_paper_and_live() -> None:
    state = PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D3",
        fragments=[*_market_fragments(), *_readiness_fragments()],
    ).prepared_state
    envelope = SnapshotReadService({"NIFTY": state}).read(symbol="NIFTY", decision_id="D3")
    readiness = OrderPermissionReadinessBuilder().build(decision_truth={"decision_snapshot_envelope": envelope.to_dict()})
    guard = OrderLifecycleParityGuard()

    paper = guard.evaluate(decision_id="D3", mode="PAPER", readiness=readiness, valid_until_monotonic=envelope.valid_until_monotonic)
    live = guard.evaluate(decision_id="D3", mode="LIVE", readiness=readiness, valid_until_monotonic=envelope.valid_until_monotonic)

    assert paper.approved_for_order_preparation is True
    assert live.approved_for_order_preparation is True
    assert paper.reason_codes == live.reason_codes
    assert paper.paper_order_allowed is True
    assert live.live_order_allowed is True
    assert paper.order_api_call_allowed is False


def test_order_permission_readiness_builder_blocks_kill_switch_for_both_modes() -> None:
    state = PreparedStateAssembler().assemble(
        symbol="NIFTY",
        decision_id="D4",
        fragments=[*_market_fragments(), *_readiness_fragments()],
    ).prepared_state
    envelope = SnapshotReadService({"NIFTY": state}).read(symbol="NIFTY", decision_id="D4")
    readiness = OrderPermissionReadinessBuilder().build(
        decision_truth={"decision_snapshot_envelope": envelope.to_dict()},
        kill_switch_allowed=False,
    )
    guard = OrderLifecycleParityGuard()

    paper = guard.evaluate(decision_id="D4", mode="PAPER", readiness=readiness)
    live = guard.evaluate(decision_id="D4", mode="LIVE", readiness=readiness)

    assert "kill_switch" in paper.blocked_gates
    assert "kill_switch" in live.blocked_gates
    assert paper.approved_for_order_preparation is False
    assert live.approved_for_order_preparation is False
    assert live.live_order_allowed is False


def test_execution_router_still_uses_lifecycle_before_broker_order_path() -> None:
    text = Path("optionedge_ai/execution/execution_router.py").read_text(encoding="utf-8")
    execute_block = text[text.index("    def execute("):]

    assert execute_block.index("self.lifecycle_parity.evaluate_plan(plan)") < execute_block.index("self.smart.prepare(plan)")
    assert execute_block.index("self.lifecycle_parity.evaluate_plan(plan)") < execute_block.index("self.broker.place_order_plan(prepared_plan)")
