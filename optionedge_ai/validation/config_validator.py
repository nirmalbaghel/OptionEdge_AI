from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, List

from optionedge_ai.contracts.enums import TradingMode


@dataclass(frozen=True)
class ValidationFinding:
    severity: str
    path: str
    message: str


@dataclass(frozen=True)
class ValidationReport:
    approved: bool
    findings: List[ValidationFinding] = field(default_factory=list)

    def fatal_messages(self) -> List[str]:
        return [f"{x.path}: {x.message}" for x in self.findings if x.severity == "FATAL"]

    def warning_messages(self) -> List[str]:
        return [f"{x.path}: {x.message}" for x in self.findings if x.severity == "WARN"]


class ConfigValidator:
    """Fail-fast configuration validator for trading safety.

    This validator is intentionally strict. A trading system should refuse to
    boot in LIVE/RESTRICTED mode when any mandatory safety boundary is absent.
    """

    VALID_MODES = {m.value for m in TradingMode}

    def validate(self, settings: Any) -> ValidationReport:
        findings: List[ValidationFinding] = []

        def fatal(path: str, msg: str) -> None:
            findings.append(ValidationFinding("FATAL", path, msg))

        def warn(path: str, msg: str) -> None:
            findings.append(ValidationFinding("WARN", path, msg))

        mode = str(settings.get("app.mode", "PAPER")).upper()
        if mode not in self.VALID_MODES:
            fatal("app.mode", f"Invalid mode {mode}; expected one of {sorted(self.VALID_MODES)}")

        storage = str(settings.get("storage.type", "CSV")).upper()
        if storage not in {"CSV", "DB"}:
            fatal("storage.type", "Must be CSV or DB")
        if storage == "CSV" and not settings.get("storage.csv.base_path"):
            fatal("storage.csv.base_path", "CSV storage requires base path")
        if storage == "DB" and not settings.get("storage.db.url"):
            fatal("storage.db.url", "DB storage requires db url")

        enabled = settings.get("instruments.enabled", []) or []
        if not enabled:
            fatal("instruments.enabled", "At least one instrument must be enabled")
        default_inst = settings.get("instruments.default")
        if default_inst not in enabled:
            fatal("instruments.default", "Default instrument must be present in instruments.enabled")

        required_positive = [
            "risk.max_daily_loss_pct",
            "risk.max_trade_risk_pct",
            "risk.max_trades_per_day",
            "risk.max_open_positions",
            "risk.max_lots_per_trade",
            "risk_reward.minimum_rr",
            "risk_reward.reject_below_rr",
            "risk.stale_feed_seconds",
            "execution.limit_price_buffer_pct",
        ]
        for path in required_positive:
            value = settings.get(path)
            try:
                if value is None or float(value) <= 0:
                    fatal(path, "Must be a positive number")
            except Exception:
                fatal(path, "Must be numeric")

        if float(settings.get("risk_reward.reject_below_rr", 0)) > float(settings.get("risk_reward.minimum_rr", 0)):
            fatal("risk_reward", "reject_below_rr cannot be above minimum_rr")

        allow_orders = bool(settings.get("execution.allow_real_orders", False))
        dry_run = bool(settings.get("execution.dry_run_live_orders", True))
        data_source = str(settings.get("data.source", "KITE")).upper()
        if data_source != "KITE":
            fatal("data.source", "OptionEdge_AI uses real Kite market data only. Set data.source: KITE")
        if bool(settings.get("data.allow_demo_fallback", False)):
            fatal("data.allow_demo_fallback", "Demo/sample fallback is not allowed in any trading mode. Set false.")

        trading_modes = {"PAPER", "SHADOW", "RESTRICTED", "LIVE"}
        if mode in trading_modes:
            if not settings.get("broker.api_key") or not settings.get("broker.access_token"):
                fatal("broker", f"{mode} requires Kite API key and access token because even PAPER mode uses real live market data")
            else:
                warn("broker", f"{mode} requires Kite API key and access token because even PAPER mode uses real live market data")

        if mode in {"LIVE", "RESTRICTED"}:
            if not settings.get("broker.instrument_cache_path"):
                fatal("broker.instrument_cache_path", "Instrument cache path is mandatory")
            if not bool(settings.get("risk.emergency_squareoff", False)):
                fatal("risk.emergency_squareoff", "LIVE/RESTRICTED requires emergency squareoff enabled")
            if not bool(settings.get("execution.no_market_fallback", True)):
                fatal("execution.no_market_fallback", "Options live mode must not fallback to market orders by default")
            if mode == "LIVE" and allow_orders and not dry_run:
                if float(settings.get("risk.max_daily_loss_pct", 999)) > 2.0:
                    fatal("risk.max_daily_loss_pct", "LIVE non-dry-run max_daily_loss_pct must be <= 2.0")
                if int(settings.get("risk.max_lots_per_trade", 999)) > int(settings.get("live_safety.max_live_lots_per_trade", 1)):
                    fatal("risk.max_lots_per_trade", "LIVE lot size exceeds live_safety cap")
        else:
            if allow_orders:
                warn("execution.allow_real_orders", "Real orders enabled outside LIVE/RESTRICTED; live executor will still refuse")


        # Phase 5 emergency/recovery controls are mandatory because real order capability exists.
        mandatory_paths = [
            "state_store.runtime_state_path",
            "manual_control.command_path",
            "manual_control.audit_path",
            "order_supervisor.max_open_age_seconds",
        ]
        for path in mandatory_paths:
            if not settings.get(path):
                fatal(path, "Mandatory emergency/recovery control config is missing")

        try:
            if int(settings.get("order_supervisor.max_open_age_seconds", 0)) <= 0:
                fatal("order_supervisor.max_open_age_seconds", "Must be positive")
        except Exception:
            fatal("order_supervisor.max_open_age_seconds", "Must be numeric")

        if mode in {"LIVE", "RESTRICTED"}:
            if not bool(settings.get("recovery.run_boot_check", True)):
                fatal("recovery.run_boot_check", "LIVE/RESTRICTED requires boot recovery check")
            if not bool(settings.get("recovery.pause_on_open_positions_at_boot", True)):
                fatal("recovery.pause_on_open_positions_at_boot", "LIVE/RESTRICTED must pause when boot detects existing positions")
            if int(settings.get("execution.live_fill_timeout_seconds", 0)) <= 0:
                fatal("execution.live_fill_timeout_seconds", "LIVE/RESTRICTED requires positive fill timeout")
            if float(settings.get("execution.live_poll_interval_seconds", 0)) <= 0:
                fatal("execution.live_poll_interval_seconds", "LIVE/RESTRICTED requires positive poll interval")

        if not bool(settings.get("logging.save_decision_logs", True)):
            fatal("logging.save_decision_logs", "Decision logs are mandatory")
        if not bool(settings.get("logging.save_learning_dataset", True)):
            fatal("logging.save_learning_dataset", "Learning dataset logs are mandatory")

        return ValidationReport(approved=not any(f.severity == "FATAL" for f in findings), findings=findings)
