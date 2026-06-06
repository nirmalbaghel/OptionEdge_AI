from __future__ import annotations
from typing import Any
from optionedge_ai.contracts.enums import TradingMode
from optionedge_ai.contracts.models import ExecutionPlan
from .paper_executor import PaperExecutor
from .order_lifecycle_state_machine import OrderLifecycleParityGuard
from .phase7_risk_order_authority import Phase7ExecutionGateway, Phase7OrderSafetyError
from optionedge_ai.execution_intelligence import SmartExecutionRouter, ExecutionQualityAnalyzer
from optionedge_ai.execution_intelligence.smart_execution_router import SmartExecutionSafetyError


class ExecutionRouter:
    """Routes PAPER/LIVE executions through the same smart execution gate.

    The existing execution flow is preserved. The only new step is a desk-grade
    execution-quality gate before either paper or live execution, so PAPER and
    LIVE behave consistently and no later code change is needed for promotion.
    """

    def __init__(self, broker: Any, settings: Any = None):
        self.broker = broker
        self.paper = PaperExecutor(settings)
        self.smart = SmartExecutionRouter(settings, broker)
        self.quality = ExecutionQualityAnalyzer()
        self.lifecycle_parity = OrderLifecycleParityGuard()
        # Phase 7 is a safety authority, not an optional optimization.  It is
        # enabled by default and can only be explicitly disabled by isolated
        # legacy/unit tests. Production config keeps it enabled.
        self.phase7_enabled = bool((settings or {}).get("phase7.enabled", True)) if hasattr(settings or {}, "get") else True
        self.phase7_gateway = Phase7ExecutionGateway(settings or {})
        self.last_phase7_authority_report = None
        self.last_phase7_fill_report = None
        self.last_smart_decision = None
        self.last_quality_report = None
        self.last_lifecycle_report = None

    def evaluate_smart_execution(self, plan: ExecutionPlan):
        return self.smart.evaluate(plan)

    def execute(self, plan: ExecutionPlan):
        phase7_report = None
        if getattr(plan, "mode", None) == TradingMode.LIVE:
            # Controlled live approval is a pre-authority human/manual gate.
            # Check it before Phase 7 reserves idempotency or journals an intent,
            # so a missing manual approval cannot consume an execution signal.
            self._assert_controlled_live_approval(plan)
        if self.phase7_enabled:
            phase7_report = self.phase7_gateway.authorize_plan(plan)
            self.last_phase7_authority_report = phase7_report
            if not phase7_report.approved:
                raise SmartExecutionSafetyError("PHASE7_ORDER_AUTHORITY_BLOCKED:" + ",".join(phase7_report.reason_codes))

        lifecycle_report = self.lifecycle_parity.evaluate_plan(plan)
        self.last_lifecycle_report = lifecycle_report
        if not lifecycle_report.approved_for_order_preparation:
            raise SmartExecutionSafetyError("ORDER_LIFECYCLE_PARITY_GATE_BLOCKED:" + ",".join(lifecycle_report.reason_codes))
        prepared_plan, smart_decision = self.smart.prepare(plan)
        self.last_smart_decision = smart_decision
        if prepared_plan.mode in {TradingMode.RESEARCH, TradingMode.PAPER, TradingMode.SHADOW}:
            if self.phase7_enabled and phase7_report is not None:
                phase7_report = self.phase7_gateway.mark_adapter_submitted(phase7_report)
                self.last_phase7_authority_report = phase7_report
                if not phase7_report.approved:
                    raise SmartExecutionSafetyError("PHASE7_ORDER_LIFECYCLE_SUBMIT_BLOCKED:" + ",".join(phase7_report.reason_codes))
            result = self.paper.execute(prepared_plan)
        elif prepared_plan.mode == TradingMode.LIVE:
            if self.phase7_enabled and phase7_report is not None and not phase7_report.live_order_call_allowed:
                raise SmartExecutionSafetyError("LIVE_ORDER_DISABLED_OR_DRY_RUN_ONLY:" + ",".join(phase7_report.reason_codes))
            if self.phase7_enabled and phase7_report is not None:
                phase7_report = self.phase7_gateway.mark_adapter_submitted(phase7_report)
                self.last_phase7_authority_report = phase7_report
                if not phase7_report.approved:
                    raise SmartExecutionSafetyError("PHASE7_ORDER_LIFECYCLE_SUBMIT_BLOCKED:" + ",".join(phase7_report.reason_codes))
            result = self.broker.place_order_plan(prepared_plan)
        else:
            raise SmartExecutionSafetyError("ORDER_SUBMIT_BLOCKED_BY_POLICY:UNKNOWN_RUNTIME_MODE")
        try:
            self.last_phase7_fill_report = self.phase7_gateway.record_adapter_result(
                result,
                expected_quantity=sum(abs(int(getattr(leg, "quantity", 0) or 0)) for leg in getattr(prepared_plan, "legs", []) or []),
                authority_result=phase7_report,
            )
        except Exception as exc:
            self.last_phase7_fill_report = {"fill_verified": False, "reason_codes": ["FILL_NOT_VERIFIED"], "diagnostics": {"exception_type": type(exc).__name__, "exception": str(exc).split("\n", 1)[0][:160]}}
        try:
            self.last_quality_report = self.quality.build_report(plan=prepared_plan, smart_decision=smart_decision, result=result)
        except Exception:
            self.last_quality_report = None
        return result

    def phase7_system_health_snapshot(self) -> dict[str, Any]:
        return self.phase7_gateway.system_health_snapshot()

# v11.28.105 compatibility: attach hard LIVE gate assertion if older class body
# was already loaded from a previous patch shape.
def _oe105_assert_controlled_live_approval(self, plan: ExecutionPlan) -> None:
    remarks = [str(r) for r in (getattr(plan, "remarks", []) or [])]
    expected = f"CONTROLLED_LIVE_APPROVED:{getattr(plan, 'decision_id', '')}"
    if expected not in remarks and "CONTROLLED_LIVE_APPROVED" not in remarks:
        raise SmartExecutionSafetyError("CONTROLLED_LIVE_GATE_NOT_APPROVED: LIVE order path blocked before broker.place_order_plan")

ExecutionRouter._assert_controlled_live_approval = _oe105_assert_controlled_live_approval
