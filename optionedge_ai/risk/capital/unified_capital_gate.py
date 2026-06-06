from __future__ import annotations

from typing import Any

from .capital_audit_logger import CapitalAuditLogger
from .capital_config import CapitalConfig
from .capital_decision import CapitalDecision, CapitalDecisionStatus
from .capital_rejection import user_message
from .capital_rules import CapitalRules
from .position_sizer import PositionSizer
from .wallet_provider_resolver import WalletProviderResolver
from optionedge_ai.execution.lot_size_guard import DynamicLotSizeGuard, LotSizeSafetyError
from optionedge_ai.small_capital import SmallCapitalStrategyGovernor


class UnifiedCapitalGate:
    """Single pre-order capital gate for PAPER and LIVE.

    Execution engines should never be called before this gate approves. The only
    mode-specific behavior is the wallet provider selected by mode.
    """

    def __init__(self, resolver: WalletProviderResolver, config: CapitalConfig, audit_logger: CapitalAuditLogger | None = None):
        self.resolver = resolver
        self.config = config
        self.sizer = PositionSizer(config)
        self.rules = CapitalRules(config)
        self.audit_logger = audit_logger or CapitalAuditLogger(config)
        self.lot_guard = DynamicLotSizeGuard()
        self.small_capital_governor = SmallCapitalStrategyGovernor(getattr(config, "small_capital_intelligence", None) or {
            "enabled": True,
            "min_capital_efficiency_score": 62.0,
            "micro_capital_min_score": 78.0,
            "allow_b_grade_reduced_size": True,
            "allow_c_grade_paper_tracking": True,
        })

    def evaluate(self, plan: Any) -> CapitalDecision:
        mode = getattr(getattr(plan, "mode", "PAPER"), "value", getattr(plan, "mode", "PAPER"))
        mode = str(mode or "PAPER").upper()
        wallet = self.resolver.resolve(mode).get_wallet_snapshot()
        symbol = self._symbol(plan)
        instrument = str(getattr(plan, "instrument", ""))

        if not self.config.enforce_for_mode(mode):
            decision = CapitalDecision(
                status=CapitalDecisionStatus.BYPASSED,
                mode=mode,
                instrument=instrument,
                symbol=symbol,
                requested_lots=0,
                approved_lots=0,
                requested_quantity=0,
                approved_quantity=0,
                required_capital=0.0,
                allowed_capital_per_trade=0.0,
                available_capital=wallet.available_capital,
                effective_capital=wallet.effective_capital,
                configured_capital=wallet.configured_capital,
                capital_buffer_amount=0.0,
                post_trade_available_capital=wallet.available_capital,
                reason_message="Capital layer disabled/bypassed for this mode.",
                user_friendly_message="Capital gate is disabled for this mode.",
                diagnostics={"wallet": wallet.to_dict()},
            )
            self.audit_logger.log(decision, plan, wallet)
            return decision

        reserve = wallet.configured_capital * self.config.capital_buffer_pct / 100.0
        deployable_after_buffer = max(0.0, wallet.available_capital - reserve)
        allowed_pct_capital = wallet.available_capital * self.config.max_capital_per_trade_pct / 100.0
        allowed_capital = round(max(0.0, min(allowed_pct_capital, deployable_after_buffer)), 2)

        lot_validation = self.lot_guard.validate_plan(plan, mode=mode)
        if not lot_validation.approved:
            decision = CapitalDecision(
                status=CapitalDecisionStatus.REJECTED,
                mode=mode,
                instrument=instrument,
                symbol=symbol,
                requested_lots=lot_validation.requested_lots,
                approved_lots=0,
                requested_quantity=max(0, lot_validation.total_leg_quantity // max(1, lot_validation.leg_count)),
                approved_quantity=0,
                required_capital=0.0,
                allowed_capital_per_trade=allowed_capital,
                available_capital=wallet.available_capital,
                effective_capital=wallet.effective_capital,
                configured_capital=wallet.configured_capital,
                capital_buffer_amount=round(reserve, 2),
                post_trade_available_capital=wallet.available_capital,
                rejection_type="LOT_SIZE_REJECTED",
                reason_code=lot_validation.reason_code,
                reason_message=lot_validation.reason_message,
                user_friendly_message=f"Trade blocked: {lot_validation.reason_message}",
                diagnostics={"wallet": wallet.to_dict(), "lot_validation": lot_validation.to_dict()},
            )
            self.audit_logger.log(decision, plan, wallet)
            return decision

        try:
            estimate = self.sizer.estimate(plan, allowed_capital)
        except LotSizeSafetyError as exc:
            decision = CapitalDecision(
                status=CapitalDecisionStatus.REJECTED,
                mode=mode,
                instrument=instrument,
                symbol=symbol,
                requested_lots=lot_validation.requested_lots,
                approved_lots=0,
                requested_quantity=lot_validation.executable_quantity,
                approved_quantity=0,
                required_capital=0.0,
                allowed_capital_per_trade=allowed_capital,
                available_capital=wallet.available_capital,
                effective_capital=wallet.effective_capital,
                configured_capital=wallet.configured_capital,
                capital_buffer_amount=round(reserve, 2),
                post_trade_available_capital=wallet.available_capital,
                rejection_type="LOT_SIZE_REJECTED",
                reason_code="LOT_SIZE_SIZING_ERROR",
                reason_message=str(exc),
                user_friendly_message=f"Trade blocked: {exc}",
                diagnostics={"wallet": wallet.to_dict(), "lot_validation": lot_validation.to_dict()},
            )
            self.audit_logger.log(decision, plan, wallet)
            return decision

        ok, code, message = self.rules.validate(wallet, estimate, allowed_capital)
        if not ok:
            decision = CapitalDecision(
                status=CapitalDecisionStatus.REJECTED,
                mode=mode,
                instrument=instrument,
                symbol=symbol,
                requested_lots=estimate.requested_lots,
                approved_lots=0,
                requested_quantity=estimate.requested_quantity,
                approved_quantity=0,
                required_capital=estimate.required_capital,
                allowed_capital_per_trade=allowed_capital,
                available_capital=wallet.available_capital,
                effective_capital=wallet.effective_capital,
                configured_capital=wallet.configured_capital,
                capital_buffer_amount=round(reserve, 2),
                post_trade_available_capital=wallet.available_capital,
                rejection_type="CAPITAL_REJECTED",
                reason_code=code,
                reason_message=message,
                user_friendly_message=user_message(code or "", message),
                diagnostics={"wallet": wallet.to_dict(), "position_size": estimate.__dict__, "lot_validation": lot_validation.to_dict()},
            )
            self.audit_logger.log(decision, plan, wallet)
            return decision

        strategy_name = str(getattr(plan, "strategy", "") or getattr(plan, "strategy_name", "") or getattr(plan, "selected_strategy", "") or "UNKNOWN")
        rr_obj = getattr(plan, "rr", None) or getattr(plan, "risk_reward", None)
        entry_obj = getattr(plan, "entry", None) or getattr(plan, "entry_signal", None)
        sc_candidate = {
            "strategy": strategy_name,
            "required_capital": estimate.required_capital,
            "max_loss": getattr(rr_obj, "max_loss", None) or estimate.required_capital,
            "expected_reward": getattr(rr_obj, "max_profit", None) or getattr(plan, "expected_reward", 0.0),
            "expected_value": getattr(rr_obj, "expected_value", None) or getattr(rr_obj, "net_expected_value", None) or getattr(plan, "expected_value", 0.0),
            "risk_reward": getattr(rr_obj, "rr_ratio", None) or getattr(plan, "risk_reward", 0.0),
            "probability_of_profit": getattr(rr_obj, "probability_of_profit", None) or getattr(plan, "probability_of_profit", 0.0),
            "liquidity_score": getattr(plan, "liquidity_score", 75.0),
            "expected_slippage_pct": getattr(plan, "expected_slippage_pct", 0.0),
            "lot_size": estimate.lot_size,
        }
        # Preserve optional institutional metadata produced by upstream gates.
        for attr in ("days_to_expiry", "dte", "is_same_day_expiry", "expected_move_pct", "premium_decay_pct", "theta_decay_pct", "atm_iv", "realized_vol", "iv_rank", "iv_percentile", "regime", "market_regime", "trade_quality_score", "final_score", "exit_reliability_score", "open_exposure", "capital_blocked", "daily_realized_loss", "trades_today", "consecutive_losses", "winning_streak", "drawdown_pct"):
            if hasattr(plan, attr):
                sc_candidate[attr] = getattr(plan, attr)
        meta = getattr(plan, "metadata", None)
        if isinstance(meta, dict):
            sc_candidate.update({k: v for k, v in meta.items() if k not in sc_candidate})
        small_capital = self.small_capital_governor.evaluate(
            candidate=sc_candidate,
            available_capital=wallet.available_capital,
            lot_size=estimate.lot_size,
            mode=mode,
        )
        if not small_capital.approved:
            decision = CapitalDecision(
                status=CapitalDecisionStatus.REJECTED,
                mode=mode,
                instrument=instrument,
                symbol=symbol,
                requested_lots=estimate.requested_lots,
                approved_lots=0,
                requested_quantity=estimate.requested_quantity,
                approved_quantity=0,
                required_capital=estimate.required_capital,
                allowed_capital_per_trade=allowed_capital,
                available_capital=wallet.available_capital,
                effective_capital=wallet.effective_capital,
                configured_capital=wallet.configured_capital,
                capital_buffer_amount=round(reserve, 2),
                post_trade_available_capital=wallet.available_capital,
                rejection_type="SMALL_CAPITAL_REJECTED",
                reason_code="CAPITAL_EFFICIENCY_GATE_FAILED",
                reason_message=small_capital.reason,
                user_friendly_message=f"Trade blocked by small-capital intelligence: {small_capital.reason}",
                diagnostics={"wallet": wallet.to_dict(), "position_size": estimate.__dict__, "lot_validation": lot_validation.to_dict(), "small_capital": small_capital.to_dict()},
            )
            self.audit_logger.log(decision, plan, wallet)
            return decision

        approved_lots = min(estimate.requested_lots, estimate.max_affordable_lots, max(1, small_capital.suggested_lots or 1))
        approved_qty = approved_lots * estimate.lot_size
        approved_required_capital = round(estimate.unit_capital_per_lot * approved_lots, 2) if approved_lots < estimate.requested_lots else estimate.required_capital
        decision = CapitalDecision(
            status=CapitalDecisionStatus.APPROVED,
            mode=mode,
            instrument=instrument,
            symbol=symbol,
            requested_lots=estimate.requested_lots,
            approved_lots=approved_lots,
            requested_quantity=estimate.requested_quantity,
            approved_quantity=approved_qty,
            required_capital=estimate.required_capital,
            allowed_capital_per_trade=allowed_capital,
            available_capital=wallet.available_capital,
            effective_capital=wallet.effective_capital,
            configured_capital=wallet.configured_capital,
            capital_buffer_amount=round(reserve, 2),
            post_trade_available_capital=round(max(0.0, wallet.available_capital - approved_required_capital), 2),
            reason_message="Trade approved by unified capital gate.",
            user_friendly_message="Capital approved. Trade can proceed.",
            diagnostics={"wallet": wallet.to_dict(), "position_size": estimate.__dict__, "lot_validation": lot_validation.to_dict(), "small_capital": small_capital.to_dict()},
        )
        self.audit_logger.log(decision, plan, wallet)
        return decision

    def resize_plan_if_needed(self, plan: Any, decision: CapitalDecision) -> Any:
        if not decision.approved or decision.approved_lots <= 0:
            return plan
        if decision.approved_lots and decision.approved_lots < decision.requested_lots:
            return self.sizer.resize_plan_to_lots(plan, decision.approved_lots)
        return plan

    def _symbol(self, plan: Any) -> str:
        legs = getattr(plan, "legs", []) or []
        symbols = [getattr(l, "tradingsymbol", None) or getattr(l, "symbol_hint", "") for l in legs]
        return ", ".join([s for s in symbols if s])
