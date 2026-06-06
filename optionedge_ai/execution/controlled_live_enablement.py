from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from hashlib import sha256
from typing import Any, Dict, Iterable, List, Optional, Sequence

from optionedge_ai.contracts.enums import TransactionType, TradingMode
from optionedge_ai.contracts.models import ExecutionPlan, SCHEMA_VERSION
from optionedge_ai.execution.restricted_live_dry_run import RestrictedLiveDryRunReport


MANUAL_APPROVAL_MISSING = "MANUAL_APPROVAL_MISSING"
MANUAL_APPROVAL_EXPIRED = "MANUAL_APPROVAL_EXPIRED"
CONTROLLED_LIVE_NOT_ENABLED = "CONTROLLED_LIVE_NOT_ENABLED"
MULTIPLE_LIVE_TRADES_BLOCKED = "MULTIPLE_LIVE_TRADES_BLOCKED"
UNDEFINED_RISK_STRATEGY_BLOCKED = "UNDEFINED_RISK_STRATEGY_BLOCKED"
DAILY_LOSS_LIMIT_BREACHED = "DAILY_LOSS_LIMIT_BREACHED"
PER_TRADE_RISK_LIMIT_BREACHED = "PER_TRADE_RISK_LIMIT_BREACHED"
RESTRICTED_DRY_RUN_NOT_APPROVED = "RESTRICTED_DRY_RUN_NOT_APPROVED"
BROKER_TRUTH_NOT_APPROVED = "BROKER_TRUTH_NOT_APPROVED"
PROTECTION_PREVIEW_NOT_READY = "PROTECTION_PREVIEW_NOT_READY"
ORDER_PREVIEW_NOT_READY = "ORDER_PREVIEW_NOT_READY"
MANUAL_APPROVAL_DECISION_MISMATCH = "MANUAL_APPROVAL_DECISION_MISMATCH"
MANUAL_APPROVAL_STRATEGY_MISMATCH = "MANUAL_APPROVAL_STRATEGY_MISMATCH"
MANUAL_APPROVAL_REVOKED = "MANUAL_APPROVAL_REVOKED"
MANUAL_APPROVAL_RISK_CHANGED = "MANUAL_APPROVAL_RISK_CHANGED"
MANUAL_APPROVAL_ORDER_PREVIEW_CHANGED = "MANUAL_APPROVAL_ORDER_PREVIEW_CHANGED"
DATA_TRUTH_UNSAFE = "DATA_TRUTH_UNSAFE"
CAPITAL_TRUTH_UNSAFE = "CAPITAL_TRUTH_UNSAFE"
KILL_SWITCH_ACTIVE = "KILL_SWITCH_ACTIVE"

CONTROLLED_LIVE_REQUESTED = "CONTROLLED_LIVE_REQUESTED"
AWAITING_MANUAL_APPROVAL = "AWAITING_MANUAL_APPROVAL"
MANUAL_APPROVAL_EXPIRED_STATUS = "MANUAL_APPROVAL_EXPIRED"
CONTROLLED_LIVE_APPROVED = "CONTROLLED_LIVE_APPROVED"
CONTROLLED_LIVE_BLOCKED = "CONTROLLED_LIVE_BLOCKED"
CONTROLLED_LIVE_ERROR = "CONTROLLED_LIVE_ERROR"


@dataclass(frozen=True)
class ManualApprovalRecord:
    decision_id: str
    strategy: str
    symbol: str
    expiry: str = ""
    legs: List[Dict[str, Any]] = field(default_factory=list)
    max_loss: float = 0.0
    capital_required: float = 0.0
    approved: bool = True
    approval_timestamp: str = ""
    expiry_timestamp: str = ""
    approver: str = "UNKNOWN"
    source: str = "MANUAL"
    revoked: bool = False
    order_preview_hash: str = ""
    risk_hash: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_any(cls, value: Any) -> Optional["ManualApprovalRecord"]:
        if value is None:
            return None
        if isinstance(value, cls):
            return value
        if hasattr(value, "to_dict"):
            value = value.to_dict()
        elif hasattr(value, "__dict__") and not isinstance(value, dict):
            value = dict(value.__dict__)
        if not isinstance(value, dict):
            return None
        return cls(
            decision_id=str(value.get("decision_id") or value.get("decisionId") or ""),
            strategy=str(value.get("strategy") or value.get("strategy_name") or ""),
            symbol=str(value.get("symbol") or value.get("instrument") or ""),
            expiry=str(value.get("expiry") or ""),
            legs=list(value.get("legs") or []),
            max_loss=float(value.get("max_loss") or value.get("max_loss_estimate") or 0.0),
            capital_required=float(value.get("capital_required") or value.get("capital_blocked") or value.get("required_capital") or 0.0),
            approved=bool(value.get("approved", value.get("status", "APPROVED") in {"APPROVED", "YES", "ALLOW"})),
            approval_timestamp=str(value.get("approval_timestamp") or value.get("approved_at") or ""),
            expiry_timestamp=str(value.get("expiry_timestamp") or value.get("expires_at") or value.get("approval_expiry") or ""),
            approver=str(value.get("approver") or value.get("user") or "UNKNOWN"),
            source=str(value.get("source") or value.get("channel") or "MANUAL"),
            revoked=bool(value.get("revoked") or str(value.get("status", "")).upper() == "REVOKED"),
            order_preview_hash=str(value.get("order_preview_hash") or ""),
            risk_hash=str(value.get("risk_hash") or ""),
            metadata=dict(value.get("metadata") or {}),
        )

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class ControlledLiveStateEvent:
    timestamp: str
    decision_id: str
    strategy: str
    symbol: str
    state: str
    reason: str
    evidence: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


class ControlledLiveStateMachine:
    STATES = {
        CONTROLLED_LIVE_REQUESTED,
        AWAITING_MANUAL_APPROVAL,
        MANUAL_APPROVAL_EXPIRED_STATUS,
        CONTROLLED_LIVE_APPROVED,
        CONTROLLED_LIVE_BLOCKED,
        CONTROLLED_LIVE_ERROR,
    }
    ALLOWED = {
        "START": {CONTROLLED_LIVE_REQUESTED},
        CONTROLLED_LIVE_REQUESTED: {AWAITING_MANUAL_APPROVAL, MANUAL_APPROVAL_EXPIRED_STATUS, CONTROLLED_LIVE_APPROVED, CONTROLLED_LIVE_BLOCKED, CONTROLLED_LIVE_ERROR},
        AWAITING_MANUAL_APPROVAL: {MANUAL_APPROVAL_EXPIRED_STATUS, CONTROLLED_LIVE_APPROVED, CONTROLLED_LIVE_BLOCKED, CONTROLLED_LIVE_ERROR},
        MANUAL_APPROVAL_EXPIRED_STATUS: {CONTROLLED_LIVE_BLOCKED, CONTROLLED_LIVE_ERROR},
        CONTROLLED_LIVE_APPROVED: set(),
        CONTROLLED_LIVE_BLOCKED: set(),
        CONTROLLED_LIVE_ERROR: set(),
    }

    def __init__(self, decision_id: str, strategy: str, symbol: str):
        self.decision_id = decision_id
        self.strategy = strategy
        self.symbol = symbol
        self.state = "START"
        self.events: List[ControlledLiveStateEvent] = []

    def transition(self, target: str, reason: str, evidence: Optional[Dict[str, Any]] = None) -> None:
        target = str(target or "").upper()
        if target not in self.STATES:
            self._record(CONTROLLED_LIVE_ERROR, f"INVALID_STATE_{target}", evidence or {})
            raise ValueError(f"Invalid controlled live state: {target}")
        if target not in self.ALLOWED.get(self.state, set()):
            self._record(CONTROLLED_LIVE_ERROR, f"INVALID_TRANSITION_{self.state}_TO_{target}", evidence or {})
            raise ValueError(f"Invalid controlled live transition: {self.state} -> {target}")
        self._record(target, reason, evidence or {})
        self.state = target

    def _record(self, state: str, reason: str, evidence: Dict[str, Any]) -> None:
        self.events.append(ControlledLiveStateEvent(
            timestamp=datetime.now().isoformat(timespec="seconds"),
            decision_id=self.decision_id,
            strategy=self.strategy,
            symbol=self.symbol,
            state=state,
            reason=reason,
            evidence=evidence,
        ))


@dataclass(frozen=True)
class ControlledLiveEnablementReport:
    schema_version: str
    timestamp: str
    decision_id: str
    strategy: str
    symbol: str
    status: str
    approved: bool
    block_codes: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    manual_approval_status: str = "UNKNOWN"
    approval_expiry: str = ""
    dry_run_status: str = "UNKNOWN"
    broker_truth_status: str = "UNKNOWN"
    order_preview_status: str = "UNKNOWN"
    protection_preview_status: str = "UNKNOWN"
    real_order_placement: str = "NOT_CALLED_CONTROLLED_LIVE_GATE"
    state_events: List[ControlledLiveStateEvent] = field(default_factory=list)
    approval_metadata: Dict[str, Any] = field(default_factory=dict)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        out = asdict(self)
        out["state_events"] = [e.to_dict() for e in self.state_events]
        return out

    def approval_remark(self) -> str:
        return f"CONTROLLED_LIVE_APPROVED:{self.decision_id}" if self.approved else "CONTROLLED_LIVE_BLOCKED"


class ControlledLiveEnablementGate:
    """Strict controlled-LIVE gate.

    This gate never places orders. It validates that a restricted live dry-run is
    already approved, manual approval is present/fresh, risk/capital/data/broker
    gates are still safe, and the strategy is defined-risk before the execution
    router is allowed to call any live order path.
    """

    def __init__(self, settings: Any = None):
        self.settings = settings

    def evaluate(
        self,
        *,
        plan: ExecutionPlan,
        dry_run_report: RestrictedLiveDryRunReport | Dict[str, Any] | Any,
        manual_approval: ManualApprovalRecord | Dict[str, Any] | Any = None,
        open_live_trades: int = 0,
        daily_pnl: float = 0.0,
        data_truth_safe: bool = True,
        capital_truth_safe: bool = True,
        kill_switch_decision: Any = None,
    ) -> ControlledLiveEnablementReport:
        sm = ControlledLiveStateMachine(plan.decision_id, plan.strategy_name, plan.instrument)
        sm.transition(CONTROLLED_LIVE_REQUESTED, "Controlled LIVE enablement requested", {"decision_id": plan.decision_id})
        block_codes: List[str] = []
        warnings: List[str] = []
        metadata: Dict[str, Any] = {"real_order_placement_called": False, "mode": _mode(plan), "open_live_trades": int(open_live_trades or 0)}

        dry = _normalise_dry_run(dry_run_report)
        approval = ManualApprovalRecord.from_any(manual_approval)
        approval_status = "UNKNOWN"

        if not bool(_get_setting(self.settings, "controlled_live.enabled", False)):
            block_codes.append(CONTROLLED_LIVE_NOT_ENABLED)
        if _kill_active(kill_switch_decision):
            block_codes.append(KILL_SWITCH_ACTIVE)
        if not data_truth_safe:
            block_codes.append(DATA_TRUTH_UNSAFE)
        if not capital_truth_safe:
            block_codes.append(CAPITAL_TRUTH_UNSAFE)
        if _mode(plan) != TradingMode.LIVE.value:
            warnings.append("CONTROLLED_LIVE_GATE_EVALUATED_FOR_NON_LIVE_PLAN")

        if not dry.get("approved", False):
            block_codes.append(RESTRICTED_DRY_RUN_NOT_APPROVED)
        if str(dry.get("broker_truth_status") or "").upper() not in {"SAFE", "APPROVED", "MATCHED"}:
            block_codes.append(BROKER_TRUTH_NOT_APPROVED)
        if str(dry.get("protection_plan_status") or "").upper() != "READY":
            block_codes.append(PROTECTION_PREVIEW_NOT_READY)
        if int(dry.get("order_count") or 0) <= 0 or not list(dry.get("order_preview") or []):
            block_codes.append(ORDER_PREVIEW_NOT_READY)
        if list(dry.get("block_codes") or []):
            block_codes.append(RESTRICTED_DRY_RUN_NOT_APPROVED)

        if int(open_live_trades or 0) >= int(_get_setting(self.settings, "controlled_live.max_open_live_trades", 1)):
            block_codes.append(MULTIPLE_LIVE_TRADES_BLOCKED)
        if not _is_defined_risk(plan):
            block_codes.append(UNDEFINED_RISK_STRATEGY_BLOCKED)

        max_daily_loss = abs(float(_get_setting(self.settings, "controlled_live.max_daily_loss", 0.0) or 0.0))
        if max_daily_loss and float(daily_pnl or 0.0) <= -max_daily_loss:
            block_codes.append(DAILY_LOSS_LIMIT_BREACHED)
        max_per_trade_risk = abs(float(_get_setting(self.settings, "controlled_live.max_per_trade_risk", 0.0) or 0.0))
        plan_max_loss = abs(float(getattr(plan.risk_reward, "max_loss", 0.0) or 0.0))
        if max_per_trade_risk and plan_max_loss > max_per_trade_risk:
            block_codes.append(PER_TRADE_RISK_LIMIT_BREACHED)

        if approval is None or not approval.approved:
            block_codes.append(MANUAL_APPROVAL_MISSING)
            approval_status = "MISSING"
            try:
                sm.transition(AWAITING_MANUAL_APPROVAL, "Manual approval is missing", {"block_code": MANUAL_APPROVAL_MISSING})
            except ValueError:
                pass
        else:
            approval_status = "APPROVED"
            approval_blocks = self._validate_approval(plan, dry, approval)
            block_codes.extend(approval_blocks)
            if MANUAL_APPROVAL_EXPIRED in approval_blocks:
                approval_status = "EXPIRED"
                try:
                    sm.transition(MANUAL_APPROVAL_EXPIRED_STATUS, "Manual approval expired", approval.to_dict())
                except ValueError:
                    pass
            elif approval_blocks:
                approval_status = "INVALID"

        block_codes = list(dict.fromkeys(block_codes))
        approved = not block_codes
        final_state = CONTROLLED_LIVE_APPROVED if approved else CONTROLLED_LIVE_BLOCKED
        try:
            sm.transition(final_state, "Controlled LIVE approved" if approved else "Controlled LIVE blocked", {"block_codes": block_codes})
        except ValueError:
            pass

        return ControlledLiveEnablementReport(
            schema_version=SCHEMA_VERSION,
            timestamp=datetime.now().isoformat(timespec="seconds"),
            decision_id=plan.decision_id,
            strategy=plan.strategy_name,
            symbol=plan.instrument,
            status=final_state,
            approved=approved,
            block_codes=block_codes,
            warnings=warnings,
            manual_approval_status=approval_status,
            approval_expiry=(approval.expiry_timestamp if approval else ""),
            dry_run_status=str(dry.get("status") or "UNKNOWN"),
            broker_truth_status=str(dry.get("broker_truth_status") or "UNKNOWN"),
            order_preview_status="READY" if int(dry.get("order_count") or 0) > 0 and list(dry.get("order_preview") or []) else "MISSING",
            protection_preview_status=str(dry.get("protection_plan_status") or "UNKNOWN"),
            state_events=sm.events,
            approval_metadata=(approval.to_dict() if approval else {}),
            metadata={**metadata, "risk_hash": self._risk_hash(plan), "order_preview_hash": _order_preview_hash(dry.get("order_preview") or [])},
        )

    def _validate_approval(self, plan: ExecutionPlan, dry: Dict[str, Any], approval: ManualApprovalRecord) -> List[str]:
        out: List[str] = []
        if approval.revoked:
            out.append(MANUAL_APPROVAL_REVOKED)
        if approval.decision_id and approval.decision_id != plan.decision_id:
            out.append(MANUAL_APPROVAL_DECISION_MISMATCH)
        if approval.strategy and approval.strategy != plan.strategy_name:
            out.append(MANUAL_APPROVAL_STRATEGY_MISMATCH)
        if _is_expired(approval.expiry_timestamp):
            out.append(MANUAL_APPROVAL_EXPIRED)
        if approval.max_loss and abs(float(approval.max_loss) - abs(float(getattr(plan.risk_reward, "max_loss", 0.0) or 0.0))) > 0.01:
            out.append(MANUAL_APPROVAL_RISK_CHANGED)
        if approval.capital_required and abs(float(approval.capital_required) - abs(float(getattr(plan.risk_reward, "max_loss", 0.0) or 0.0))) > max(1.0, float(approval.capital_required) * 0.05):
            out.append(MANUAL_APPROVAL_RISK_CHANGED)
        current_order_hash = _order_preview_hash(dry.get("order_preview") or [])
        if approval.order_preview_hash and approval.order_preview_hash != current_order_hash:
            out.append(MANUAL_APPROVAL_ORDER_PREVIEW_CHANGED)
        if approval.risk_hash and approval.risk_hash != self._risk_hash(plan):
            out.append(MANUAL_APPROVAL_RISK_CHANGED)
        return list(dict.fromkeys(out))

    def _risk_hash(self, plan: ExecutionPlan) -> str:
        payload = {
            "decision_id": plan.decision_id,
            "strategy": plan.strategy_name,
            "instrument": plan.instrument,
            "max_loss": float(getattr(plan.risk_reward, "max_loss", 0.0) or 0.0),
            "max_profit": float(getattr(plan.risk_reward, "max_profit", 0.0) or 0.0),
            "rr_ratio": float(getattr(plan.risk_reward, "rr_ratio", 0.0) or 0.0),
            "legs": [_leg_key(l) for l in plan.legs],
        }
        return sha256(repr(payload).encode("utf-8")).hexdigest()


def _normalise_dry_run(value: RestrictedLiveDryRunReport | Dict[str, Any] | Any) -> Dict[str, Any]:
    if value is None:
        return {"approved": False, "status": "MISSING", "block_codes": [RESTRICTED_DRY_RUN_NOT_APPROVED]}
    if hasattr(value, "to_dict"):
        return value.to_dict()
    if isinstance(value, dict):
        return dict(value)
    if hasattr(value, "__dict__"):
        return dict(value.__dict__)
    return {"approved": False, "status": "INVALID", "block_codes": [RESTRICTED_DRY_RUN_NOT_APPROVED]}


def _mode(plan: ExecutionPlan) -> str:
    return plan.mode.value if hasattr(plan.mode, "value") else str(plan.mode)


def _get_setting(settings: Any, key: str, default: Any = None) -> Any:
    if settings is None:
        return default
    if hasattr(settings, "get"):
        try:
            return settings.get(key, default)
        except TypeError:
            pass
    if isinstance(settings, dict):
        cur: Any = settings
        for part in key.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur
    return default


def _kill_active(decision: Any) -> bool:
    if decision is None:
        return False
    if isinstance(decision, dict):
        return bool(decision.get("kill_active") or not decision.get("approved", True))
    return bool(getattr(decision, "kill_active", False) or not getattr(decision, "approved", True))


def _is_defined_risk(plan: ExecutionPlan) -> bool:
    sells = [l for l in plan.legs if _txn(l) == TransactionType.SELL.value]
    buys = [l for l in plan.legs if _txn(l) == TransactionType.BUY.value]
    if sells and not buys:
        return False
    if not plan.legs:
        return False
    # A single long option has defined premium risk. Multi-leg debit/credit spreads
    # need at least one buy hedge when a short leg exists.
    return True


def _txn(leg: Any) -> str:
    t = getattr(leg, "transaction", "")
    return t.value if hasattr(t, "value") else str(t)


def _leg_key(leg: Any) -> Dict[str, Any]:
    opt = getattr(leg, "option_type", "")
    txn = getattr(leg, "transaction", "")
    return {
        "tradingsymbol": getattr(leg, "tradingsymbol", ""),
        "instrument": getattr(leg, "instrument", ""),
        "expiry": getattr(leg, "expiry", ""),
        "strike": getattr(leg, "strike", None),
        "option_type": opt.value if hasattr(opt, "value") else str(opt),
        "transaction": txn.value if hasattr(txn, "value") else str(txn),
        "quantity": int(getattr(leg, "quantity", 0) or 0),
        "lot_size": int(getattr(leg, "lot_size", 0) or 0),
    }


def _order_preview_hash(rows: Sequence[Dict[str, Any]]) -> str:
    normalized = []
    for row in rows or []:
        normalized.append({
            "exchange": row.get("exchange"),
            "tradingsymbol": row.get("tradingsymbol"),
            "transaction_type": row.get("transaction_type"),
            "quantity": int(row.get("quantity") or 0),
            "product": row.get("product"),
            "order_type": row.get("order_type"),
            "price": row.get("price"),
            "tag": row.get("tag"),
        })
    return sha256(repr(normalized).encode("utf-8")).hexdigest()


def _is_expired(value: str) -> bool:
    if not value:
        return False
    text = str(value).strip()
    try:
        # Support ISO strings with optional Z suffix.
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except Exception:
        return False
    now = datetime.now(dt.tzinfo) if dt.tzinfo else datetime.now()
    return dt < now
