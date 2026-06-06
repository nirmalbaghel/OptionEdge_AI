from optionedge_ai.unified_truth.unified_recovery_truth import UnifiedRecoveryRestartAuthority
from optionedge_ai.unified_truth.unified_truth_enforcement import UnifiedTruthHardEnforcer, DEFAULT_PRE_ORDER_REQUIRED_LAYERS


def test_recovery_restart_normal_runtime_allows():
    authority = UnifiedRecoveryRestartAuthority()
    result = authority.evaluate_record("decision_summary", {"instrument": "NIFTY", "decision_id": "D1"})
    assert result.recovery_status == "RECOVERY_NOT_REQUIRED"
    assert result.recovery_action.startswith("ALLOW")
    assert result.startup_reconciliation_required is False


def test_recovery_restart_pending_order_blocks():
    authority = UnifiedRecoveryRestartAuthority()
    result = authority.evaluate_record(
        "restart_state_reconciliation",
        {
            "instrument": "BANKNIFTY",
            "pending_orders": [{"order_id": "O1", "status": "OPEN"}],
            "open_positions": [],
            "broker_reconciled": True,
            "last_truth_snapshot_restored": True,
        },
    )
    assert result.recovery_status == "PENDING_ORDER_REQUIRES_RECOVERY"
    assert result.recovery_action == "NO_TRADE"
    assert result.pending_order_count == 1
    assert result.startup_reconciliation_required is True


def test_recovery_restart_protection_missing_blocks():
    authority = UnifiedRecoveryRestartAuthority()
    result = authority.evaluate_record(
        "startup_position_reconciliation",
        {
            "instrument": "BANKNIFTY",
            "open_position_count": 1,
            "pending_order_count": 0,
            "protection_status": "MISSING",
            "open_trade_ids": ["T1"],
            "broker_reconciled": True,
            "last_truth_snapshot_restored": True,
        },
    )
    assert result.recovery_status == "PROTECTION_MISSING_AFTER_RESTART"
    assert result.recovery_action == "NO_TRADE"
    assert result.unprotected_position_count == 1


def test_recovery_restart_layer_is_hard_enforced():
    assert "RECOVERY_RESTART_TRUTH" in DEFAULT_PRE_ORDER_REQUIRED_LAYERS
    enforcer = UnifiedTruthHardEnforcer()
    assert "RECOVERY_RESTART_TRUTH" in enforcer.required_layers
