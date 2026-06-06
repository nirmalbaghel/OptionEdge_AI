from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any, List


@dataclass
class RejectionClassification:
    primary: str
    secondary: List[str] = field(default_factory=list)
    stage: str = "UNKNOWN"
    severity: str = "WARNING"
    explanation: str = ""


class RejectionClassifier:
    """Converts raw risk/eligibility strings into stable rejection categories."""

    ORDER = [
        "KILL_SWITCH_ACTIVE", "MANUAL_OVERRIDE",
        "DATA_UNSAFE_BID_ASK_DEPTH_MISSING", "DATA_UNSAFE_STALE_OPTION_QUOTES", "DATA_UNSAFE_QUOTE_TIMESTAMP_MISSING",
        "DATA_UNSAFE_INSTRUMENT_MASTER", "DATA_UNSAFE_GREEKS_UNSAFE", "DATA_UNSAFE_OI_MISSING",
        "DATA_UNSAFE_KITE_CLIENT_UNAVAILABLE", "DATA_UNSAFE_OPTION_CHAIN_UNAVAILABLE", "DATA_UNSAFE_MTF_UNAVAILABLE", "DATA_UNSAFE_EXTERNAL_CONTEXT_STALE",
        "SNAPSHOT_FETCH_SLA_TIMEOUT", "POST_DECISION_PERSISTENCE_DELAY", "MARKET_REGIME_NO_TRADE", "CHOP_QUALITY_BLOCK", "CLOSING_CUTOFF_BLOCK",
        "ENTRY_TIMING_DEGRADED", "ENTRY_TIMING_UNAVAILABLE", "MTF_CONFIRMATION_MISSING", "EXPIRY_UNIVERSE_INSUFFICIENT",
        "FAST_PATH_ANALYSIS_ONLY", "DEEP_MATRIX_NOT_USED_FOR_EXECUTION", "AI_SHADOW_SKIPPED_HOT_PATH",
        "DATA_QUALITY_FAILED",
        "SYMBOL_RESOLUTION_FAILED", "INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN",
        "NO_APPROVED_EXECUTABLE_STRATEGY", "STRATEGY_NOT_EXECUTION_ENABLED", "STRATEGY_SCORE_BELOW_THRESHOLD",
        "FAR_EXPIRY_MISSING", "SMALL_CAPITAL_BLOCKED", "DYNAMIC_HEDGE_RUNTIME_NOT_READY",
        "REGIME_STRATEGY_MISMATCH", "DIRECTIONAL_CONTEXT_NOT_CONFIRMED", "CHART_STRATEGY_CONFLICT", "SHORT_VOL_BREAKOUT_BLOCK",
        "EXECUTABLE_PRICE_MISSING", "BID_ASK_SPREAD_TOO_WIDE", "LOW_OPTION_LIQUIDITY",
        "PREMIUM_TOO_EXPENSIVE", "RR_BELOW_THRESHOLD", "POP_EV_UNRELIABLE",
        "EXPIRY_DECAY_RISK_HIGH", "SAME_DAY_EXPIRY_BLOCKED", "MAX_LOSS_RISK_BUDGET_BLOCK",
        "MAX_LOSS_PROBABILITY_BLOCK", "CAPITAL_INSUFFICIENT", "LOT_SIZE_INVALID",
        "LOW_RR", "LOW_POP", "POP_ZERO_REQUIRES_DATA_AUDIT", "NEGATIVE_EV", "LIQUIDITY_FAILURE", "SPREAD_FAILURE",
        "GREEKS_RISK_FAILURE", "EVENT_RISK", "TIME_SEGMENT_RESTRICTION",
        "TRADE_QUALITY_BELOW_THRESHOLD", "CANDLE_CONFIRMATION_MISSING", "FAKEOUT_RISK_HIGH",
        "MARKET_PREDICTION_BLOCK", "SCORE_BELOW_THRESHOLD", "PREDICTION_CONFLICT", "PREDICTION_WAIT_SIGNAL", "TREND_NOT_CONFIRMED",
        "BROKER_OR_LIVE_DATA_FAILURE", "POSITION_LIMIT_FAILURE", "ENTRY_GATE_FAILED", "SPREAD_LEG_VALIDATION_FAILED",
    ]

    STAGE = {
        "DATA_UNSAFE_BID_ASK_DEPTH_MISSING": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_STALE_OPTION_QUOTES": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_QUOTE_TIMESTAMP_MISSING": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_INSTRUMENT_MASTER": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_GREEKS_UNSAFE": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_OI_MISSING": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_KITE_CLIENT_UNAVAILABLE": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_OPTION_CHAIN_UNAVAILABLE": "DATA_TRUTH_GATE",
        "DATA_UNSAFE_MTF_UNAVAILABLE": "ENTRY_TIMING_GATE",
        "DATA_UNSAFE_EXTERNAL_CONTEXT_STALE": "CONTEXT_FRESHNESS_GATE",
        "SNAPSHOT_FETCH_SLA_TIMEOUT": "INFRASTRUCTURE_HEALTH",
        "POST_DECISION_PERSISTENCE_DELAY": "OBSERVABILITY_HEALTH",
        "MARKET_REGIME_NO_TRADE": "REGIME_GATE",
        "CHOP_QUALITY_BLOCK": "MARKET_QUALITY_GATE",
        "CLOSING_CUTOFF_BLOCK": "TIME_FILTER_GATE",
        "ENTRY_TIMING_DEGRADED": "ENTRY_TIMING_GATE",
        "ENTRY_TIMING_UNAVAILABLE": "ENTRY_TIMING_GATE",
        "MTF_CONFIRMATION_MISSING": "ENTRY_TIMING_GATE",
        "EXPIRY_UNIVERSE_INSUFFICIENT": "EXPIRY_INTELLIGENCE_GATE",
        "FAST_PATH_ANALYSIS_ONLY": "ANALYSIS_BASIS",
        "DEEP_MATRIX_NOT_USED_FOR_EXECUTION": "ANALYSIS_BASIS",
        "AI_SHADOW_SKIPPED_HOT_PATH": "ANALYSIS_BASIS",
        "SYMBOL_RESOLUTION_FAILED": "SYMBOL_RESOLUTION",
        "INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN": "RISK_GATE",
        "NO_APPROVED_EXECUTABLE_STRATEGY": "STRATEGY_SELECTION",
        "STRATEGY_NOT_EXECUTION_ENABLED": "STRATEGY_ELIGIBILITY",
        "STRATEGY_SCORE_BELOW_THRESHOLD": "STRATEGY_ELIGIBILITY",
        "FAR_EXPIRY_MISSING": "EXPIRY_SELECTION",
        "SMALL_CAPITAL_BLOCKED": "STRATEGY_ELIGIBILITY",
        "DYNAMIC_HEDGE_RUNTIME_NOT_READY": "STRATEGY_ELIGIBILITY",
        "REGIME_STRATEGY_MISMATCH": "STRATEGY_ELIGIBILITY",
        "DIRECTIONAL_CONTEXT_NOT_CONFIRMED": "STRATEGY_ELIGIBILITY",
        "CHART_STRATEGY_CONFLICT": "STRATEGY_ELIGIBILITY",
        "SHORT_VOL_BREAKOUT_BLOCK": "STRATEGY_ELIGIBILITY",
        "EXECUTABLE_PRICE_MISSING": "EXECUTABLE_SPREAD_TRUTH",
        "BID_ASK_SPREAD_TOO_WIDE": "EXECUTABLE_SPREAD_TRUTH",
        "LOW_OPTION_LIQUIDITY": "EXECUTABLE_SPREAD_TRUTH",
        "PREMIUM_TOO_EXPENSIVE": "EXECUTABLE_SPREAD_TRUTH",
        "RR_BELOW_THRESHOLD": "RISK_REWARD",
        "POP_EV_UNRELIABLE": "RISK_REWARD_DATA_AUDIT",
        "EXPIRY_DECAY_RISK_HIGH": "EXPIRY_RISK",
        "SAME_DAY_EXPIRY_BLOCKED": "EXPIRY_RISK",
        "MAX_LOSS_RISK_BUDGET_BLOCK": "RISK_BUDGET_GATE",
        "MAX_LOSS_PROBABILITY_BLOCK": "RISK_BUDGET_GATE",
        "CAPITAL_INSUFFICIENT": "CAPITAL_GATE",
        "LOT_SIZE_INVALID": "STRATEGY_LEG_VALIDATION",
        "LOW_RR": "RISK_REWARD",
        "LOW_POP": "RISK_REWARD",
        "POP_ZERO_REQUIRES_DATA_AUDIT": "RISK_REWARD_DATA_AUDIT",
        "NEGATIVE_EV": "RISK_REWARD",
        "LIQUIDITY_FAILURE": "RISK_GATE",
        "SPREAD_FAILURE": "RISK_GATE",
        "GREEKS_RISK_FAILURE": "RISK_GATE",
        "EVENT_RISK": "EVENT_GUARD",
        "TIME_SEGMENT_RESTRICTION": "TIME_FILTER",
        "TRADE_QUALITY_BELOW_THRESHOLD": "TRADE_DECISION_INTELLIGENCE",
        "CANDLE_CONFIRMATION_MISSING": "ENTRY_CONFIRMATION",
        "FAKEOUT_RISK_HIGH": "ENTRY_CONFIRMATION",
        "MARKET_PREDICTION_BLOCK": "PREDICTION_GATE",
        "SCORE_BELOW_THRESHOLD": "TRADE_DECISION_INTELLIGENCE",
        "PREDICTION_CONFLICT": "PREDICTION_GATE",
        "PREDICTION_WAIT_SIGNAL": "PREDICTION_GATE",
        "TREND_NOT_CONFIRMED": "MARKET_STRUCTURE",
        "BROKER_OR_LIVE_DATA_FAILURE": "BROKER_DATA",
        "POSITION_LIMIT_FAILURE": "RISK_GATE",
        "ENTRY_GATE_FAILED": "ENTRY_GATE",
        "SPREAD_LEG_VALIDATION_FAILED": "STRATEGY_LEG_VALIDATION",
    }

    def classify(self, reasons: List[str] | None = None, rr: Any = None, candidate: Any = None) -> RejectionClassification:
        reasons = list(reasons or [])
        flags: set[str] = set()
        text = " | ".join(str(r) for r in reasons).lower()

        cand_primary = str(getattr(candidate, "primary_reject_reason", "") or "")
        cand_status = str(getattr(candidate, "eligibility_status", "") or "")
        if cand_status == "REJECTED_BEFORE_SCORING" and cand_primary:
            flags.add(cand_primary)

        if "data_unsafe_bid_ask_depth_missing" in text or "bid/ask depth missing" in text or "bid ask depth missing" in text:
            flags.add("DATA_UNSAFE_BID_ASK_DEPTH_MISSING")
        if "stale option" in text or "stale quote" in text or "feed stale" in text:
            flags.add("DATA_UNSAFE_STALE_OPTION_QUOTES")
        if "timestamp missing" in text or "quote timestamp" in text and "missing" in text:
            flags.add("DATA_UNSAFE_QUOTE_TIMESTAMP_MISSING")
        if "instrument master" in text and ("missing" in text or "unavailable" in text or "unsafe" in text):
            flags.add("DATA_UNSAFE_INSTRUMENT_MASTER")
        if "fallback iv" in text or "greeks unsafe" in text:
            flags.add("DATA_UNSAFE_GREEKS_UNSAFE")
        if "oi missing" in text or "open interest missing" in text:
            flags.add("DATA_UNSAFE_OI_MISSING")
        if "kite client" in text or "kite unavailable" in text:
            flags.add("DATA_UNSAFE_KITE_CLIENT_UNAVAILABLE")
        if "option chain unavailable" in text or "no option chain" in text:
            flags.add("DATA_UNSAFE_OPTION_CHAIN_UNAVAILABLE")
        if (
            "mtf unavailable" in text
            or "mtf data unavailable" in text
            or "mtf candles unavailable" in text
            or "multi timeframe" in text and "unavailable" in text
            or "cannot approve blind trade" in text
            or "mtf_confirmation_missing" in text
            or "1m" in text and "missing" in text
        ):
            flags.add("MTF_CONFIRMATION_MISSING")
        if "external context" in text and ("stale" in text or "archive" in text):
            flags.add("DATA_UNSAFE_EXTERNAL_CONTEXT_STALE")
        if "scan_timeout" in text or "snapshot_fetch_sla_timeout" in text or "snapshot fetch" in text and "timeout" in text:
            flags.add("SNAPSHOT_FETCH_SLA_TIMEOUT")
        if "post_decision" in text and ("delay" in text or "persistence" in text):
            flags.add("POST_DECISION_PERSISTENCE_DELAY")
        if "market regime is no_trade" in text or "market_regime_no_trade" in text or ("regime" in text and "no_trade" in text):
            flags.add("MARKET_REGIME_NO_TRADE")
        if "chop" in text and ("weak" in text or "quality" in text or "block" in text):
            flags.add("CHOP_QUALITY_BLOCK")
        if "closing" in text or "cutoff" in text or "no_new_trade_after_cutoff" in text:
            flags.add("CLOSING_CUTOFF_BLOCK")
        if "entry_timing_degraded" in text or "entry timing degraded" in text:
            flags.add("ENTRY_TIMING_DEGRADED")
        if "entry_timing_unavailable" in text or "entry timing unavailable" in text:
            flags.add("ENTRY_TIMING_UNAVAILABLE")
        if "term_structure" in text or "single_expiry_only" in text or "expiry universe" in text:
            flags.add("EXPIRY_UNIVERSE_INSUFFICIENT")
        if "fast_path" in text or "fast path" in text:
            flags.add("FAST_PATH_ANALYSIS_ONLY")
        if "deep_matrix" in text and "not used" in text:
            flags.add("DEEP_MATRIX_NOT_USED_FOR_EXECUTION")
        if "ai_shadow" in text and ("skipped" in text or "hot_path" in text):
            flags.add("AI_SHADOW_SKIPPED_HOT_PATH")
        if "symbol" in text and ("failed" in text or "not found" in text or "resolution" in text):
            flags.add("SYMBOL_RESOLUTION_FAILED")
        if "margin" in text and ("negative" in text or "unknown" in text or "insufficient" in text or "unavailable" in text):
            flags.add("INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN")
        if "regime" in text and ("conflict" in text or "mismatch" in text):
            flags.add("REGIME_STRATEGY_MISMATCH")
        if "chart" in text and "conflict" in text:
            flags.add("CHART_STRATEGY_CONFLICT")
        if "breakout" in text and ("short" in text or "premium" in text or "volatility" in text):
            flags.add("SHORT_VOL_BREAKOUT_BLOCK")
        if "executable_price_missing" in text or "zero_or_missing_bid" in text or "missing_ask" in text or "executable price missing" in text:
            flags.add("EXECUTABLE_PRICE_MISSING")
        if "bid_ask_spread_too_wide" in text or "wide_bid_ask" in text or "selected_leg_wide_bid_ask" in text:
            flags.add("BID_ASK_SPREAD_TOO_WIDE")
        if (
            "low_option_liquidity" in text
            or "weak_depth" in text
            or "low_volume" in text
            or "low_oi" in text
            or "selected_leg_depth_missing" in text
            or "selected_leg_bid_depth_low" in text
            or "selected_leg_ask_depth_low" in text
            or "selected_leg_volume_low" in text
        ):
            flags.add("LOW_OPTION_LIQUIDITY")
        if "premium_too_expensive" in text or "premium too expensive" in text:
            flags.add("PREMIUM_TOO_EXPENSIVE")
        if "rr_below_threshold" in text or "poor_executable_rr" in text:
            flags.add("RR_BELOW_THRESHOLD")
        if "pop_ev_unreliable" in text or "pop_ev" in text and "unreliable" in text:
            flags.add("POP_EV_UNRELIABLE")
        if "expiry_decay_risk_high" in text or "theta_decay_too_high" in text:
            flags.add("EXPIRY_DECAY_RISK_HIGH")
        if "same_day_expiry_blocked" in text:
            flags.add("SAME_DAY_EXPIRY_BLOCKED")
        if "max_loss_risk_budget_block" in text or "one loss can damage capital" in text:
            flags.add("MAX_LOSS_RISK_BUDGET_BLOCK")
        if "max_loss_probability_block" in text or "probability_of_max_loss" in text:
            flags.add("MAX_LOSS_PROBABILITY_BLOCK")
        if "capital_insufficient" in text or "capital insufficient" in text:
            flags.add("CAPITAL_INSUFFICIENT")
        if "lot_size_invalid" in text or "invalid lot" in text:
            flags.add("LOT_SIZE_INVALID")
        if "liquidity" in text:
            flags.add("LIQUIDITY_FAILURE")
        # v11.28.101: do not classify SPREAD_FAILURE merely because a
        # strategy name contains "spread" (calendar_spread, backspread,
        # bear_put_spread, etc.).  Only executable spread pricing/leg/RR
        # failures should map to SPREAD_FAILURE.
        spread_failure_terms = (
            "bid-ask spread", "bid ask spread", "spread too wide",
            "spread price unavailable", "spread width", "spread legs invalid",
            "executable spread", "spread rr invalid", "spread cost",
            "spread leg validation", "spread_leg_validation",
        )
        if any(term in text for term in spread_failure_terms):
            flags.add("SPREAD_FAILURE")
        if "no_approved_executable_strategy" in text or "no approved executable" in text:
            flags.add("NO_APPROVED_EXECUTABLE_STRATEGY")
        if "not execution enabled" in text or "strategy_not_execution_enabled" in text:
            flags.add("STRATEGY_NOT_EXECUTION_ENABLED")
        if "score below" in text or "below required" in text or "strategy_score_below_threshold" in text:
            flags.add("STRATEGY_SCORE_BELOW_THRESHOLD")
        if "far/next expiry unavailable" in text or "far expiry" in text or "next expiry" in text:
            flags.add("FAR_EXPIRY_MISSING")
        if "small capital" in text or "small_capital_blocked" in text:
            flags.add("SMALL_CAPITAL_BLOCKED")
        if "dynamic hedge" in text or "dynamic_hedge_runtime" in text or "gamma_scalping" in text:
            flags.add("DYNAMIC_HEDGE_RUNTIME_NOT_READY")
        if "directional context" in text or "bearish_directional" in text or "bullish_directional" in text:
            flags.add("DIRECTIONAL_CONTEXT_NOT_CONFIRMED")
        if "delta" in text or "gamma" in text or "vega" in text or "greeks" in text:
            flags.add("GREEKS_RISK_FAILURE")
        if "event" in text:
            flags.add("EVENT_RISK")
        if "lunch" in text or "time segment" in text or "market close" in text or "stop new trades" in text:
            flags.add("TIME_SEGMENT_RESTRICTION")
        if "data quality" in text or "kite" in text or "feed" in text or "broker" in text:
            flags.add("BROKER_OR_LIVE_DATA_FAILURE")
        if "position limit" in text or "open position" in text or "daily loss" in text or "consecutive" in text:
            flags.add("POSITION_LIMIT_FAILURE")
        if "entry" in text or "invalidation" in text:
            flags.add("ENTRY_GATE_FAILED")
        if "trade quality score" in text and ("below" in text or "threshold" in text):
            flags.add("TRADE_QUALITY_BELOW_THRESHOLD")
        if "candle confirmation" in text or "wants candle confirmation" in text or "wait for next candle" in text:
            flags.add("CANDLE_CONFIRMATION_MISSING")
        if "fakeout" in text:
            flags.add("FAKEOUT_RISK_HIGH")
        if "prediction bias conflict" in text or ("prediction" in text and "conflict" in text):
            flags.add("PREDICTION_CONFLICT")
        if "market prediction layer returned block_no_trade" in text or "block_no_trade" in text:
            flags.add("MARKET_PREDICTION_BLOCK")
        if "required score" in text and "actual" in text:
            flags.add("SCORE_BELOW_THRESHOLD")
        if "prediction layer" in text and ("wait" in text or "reduced size" in text or "confirmation" in text):
            flags.add("PREDICTION_WAIT_SIGNAL")
        if "no trend" in text or "trend not" in text or "trend is not" in text:
            flags.add("TREND_NOT_CONFIRMED")
        if "duplicate_opposite_same_contract_legs" in text or "all_legs_collapse_to_one_contract" in text:
            flags.add("SPREAD_LEG_VALIDATION_FAILED")

        if rr is not None:
            # Do not hard-code an RR threshold here. RiskRewardCalculator already
            # applies the configured threshold and stores stable flags in the RR
            # object. The classifier only translates those flags into stages.
            primary_rr = str(getattr(rr, "primary_reject_reason", "") or "")
            for flag in [primary_rr, *list(getattr(rr, "secondary_reject_reasons", []) or [])]:
                if flag:
                    flags.add(str(flag))
            try:
                pop_value = float(getattr(rr, "probability_of_profit", 0.0) or 0.0)
                if pop_value <= 0.0 and ("POP_ZERO_REQUIRES_DATA_AUDIT" in getattr(rr, "secondary_reject_reasons", []) or getattr(rr, "primary_reject_reason", "") == "POP_ZERO_REQUIRES_DATA_AUDIT"):
                    flags.add("POP_ZERO_REQUIRES_DATA_AUDIT")
                elif pop_value < 0.45:
                    flags.add("LOW_POP")
            except Exception:
                pass
            try:
                if float(getattr(rr, "net_expected_value", 0.0) or 0.0) < 0:
                    flags.add("NEGATIVE_EV")
            except Exception:
                pass

        if not flags:
            flags.add("UNCLASSIFIED_REJECTION")
        ordered = [f for f in self.ORDER if f in flags] + sorted(flags - set(self.ORDER))
        primary = ordered[0]
        stage = self.STAGE.get(primary, "RISK_REWARD" if primary in {"LOW_RR", "LOW_POP", "NEGATIVE_EV"} else "UNKNOWN")
        sev = "FATAL" if primary in {"KILL_SWITCH_ACTIVE", "SYMBOL_RESOLUTION_FAILED", "INSUFFICIENT_MARGIN_OR_BROKER_MARGIN_UNKNOWN"} else "WARNING"
        explanation = self._explain(primary, reasons, rr)
        return RejectionClassification(primary, ordered[1:], stage, sev, explanation)

    def _explain(self, primary: str, reasons: List[str], rr: Any) -> str:
        if primary.startswith("DATA_UNSAFE_"):
            return f"Live data truth blocked the decision with specific reason {primary}; do not downgrade this to generic NO_TRADE."
        if primary == "SNAPSHOT_FETCH_SLA_TIMEOUT":
            return "Snapshot/scan SLA timeout is infrastructure health, not a normal strategy rejection."
        if primary == "POST_DECISION_PERSISTENCE_DELAY":
            return "Post-decision observability/persistence delayed after decision creation; trading reason must remain separate."
        if primary == "MARKET_REGIME_NO_TRADE":
            return "Market regime gate blocked trading; classify as regime gate instead of UNKNOWN."
        if primary == "CHOP_QUALITY_BLOCK":
            return "Choppy/weak market quality blocked the setup."
        if primary == "CLOSING_CUTOFF_BLOCK":
            return "No-new-trade cutoff/closing risk blocked new entries."
        if primary in {"ENTRY_TIMING_DEGRADED", "ENTRY_TIMING_UNAVAILABLE", "MTF_CONFIRMATION_MISSING"}:
            return "Entry timing / MTF confirmation was missing or degraded; no fake lower-timeframe confirmation was used."
        if primary == "EXPIRY_UNIVERSE_INSUFFICIENT":
            return "Expiry universe is incomplete; term-structure or next/monthly expiry intelligence is limited."
        if primary in {"FAST_PATH_ANALYSIS_ONLY", "DEEP_MATRIX_NOT_USED_FOR_EXECUTION", "AI_SHADOW_SKIPPED_HOT_PATH"}:
            return "The decision basis explicitly indicates skipped/queued intelligence layers and should not be presented as full analysis."
        if primary == "NO_APPROVED_EXECUTABLE_STRATEGY":
            return "No executable PAPER/LIVE strategy survived the professional strategy, risk, liquidity, capital, and data-truth gates. Review the full strategy rejection matrix."
        if primary == "STRATEGY_NOT_EXECUTION_ENABLED":
            return "The strategy is allowed for research/audit but is not enabled in the PAPER/LIVE executable universe."
        if primary == "STRATEGY_SCORE_BELOW_THRESHOLD":
            return "The strategy-specific score is below its required approval threshold."
        if primary == "FAR_EXPIRY_MISSING":
            return "The strategy requires far/next expiry option-chain data, but the current scan snapshot does not contain it."
        if primary == "SMALL_CAPITAL_BLOCKED":
            return "The strategy is blocked by small-capital safety rules."
        if primary == "DYNAMIC_HEDGE_RUNTIME_NOT_READY":
            return "Dynamic hedge/gamma-scalping strategies are research-only until a dedicated hedge runtime and execution safety model are enabled."
        if primary == "DIRECTIONAL_CONTEXT_NOT_CONFIRMED":
            return "The market view did not provide enough directional confirmation for this strategy context."
        if primary == "EXECUTABLE_PRICE_MISSING":
            return "The selected option legs do not have complete executable bid/ask prices. Do not approve using LTP or midpoint fallback."
        if primary == "BID_ASK_SPREAD_TOO_WIDE":
            return "The selected option legs have a bid/ask spread that is too wide for safe execution."
        if primary == "LOW_OPTION_LIQUIDITY":
            return "The selected option legs do not meet depth, volume, or OI liquidity requirements."
        if primary == "PREMIUM_TOO_EXPENSIVE":
            return "The spread premium is too expensive for the configured small-capital/premium-risk limits."
        if primary == "RR_BELOW_THRESHOLD":
            return "Executable bid/ask-adjusted risk/reward is below the configured threshold."
        if primary == "POP_EV_UNRELIABLE":
            return "POP/EV or payoff bounds are missing or unreliable for the selected executable spread."
        if primary == "EXPIRY_DECAY_RISK_HIGH":
            return "Expiry/theta/premium decay risk is too high for this spread."
        if primary == "SAME_DAY_EXPIRY_BLOCKED":
            return "Same-day expiry spread was blocked by small-capital expiry safety rules."
        if primary == "CAPITAL_INSUFFICIENT":
            return "Available capital is insufficient for the executable spread max-loss/capital requirement."
        if primary == "LOT_SIZE_INVALID":
            return "Selected leg quantity is not aligned to the instrument lot size."
        if primary == "LOW_RR" and rr is not None:
            return f"Risk/reward below minimum: rr={getattr(rr, 'rr_ratio', None)}."
        if primary == "LOW_POP" and rr is not None:
            return f"Probability of profit below threshold: pop={getattr(rr, 'probability_of_profit', None)}."
        if primary == "POP_ZERO_REQUIRES_DATA_AUDIT":
            return "POP is zero or unreliable. The system must audit option-chain freshness, IV/Greeks and scenario quality before treating this as a normal LOW_POP rejection."
        if primary == "NEGATIVE_EV" and rr is not None:
            return f"Net expected value is negative after costs/slippage: net_ev={getattr(rr, 'net_expected_value', None)}."
        if primary == "TRADE_QUALITY_BELOW_THRESHOLD":
            return "Trade rejected because the trade quality score is below the minimum approval threshold. Wait for a cleaner setup."
        if primary == "CANDLE_CONFIRMATION_MISSING":
            return "Trade rejected because candle confirmation is missing. Wait for the next candle to confirm direction."
        if primary == "FAKEOUT_RISK_HIGH":
            return "Trade rejected because fakeout risk is high. The move can reverse quickly from this area."
        if primary == "MARKET_PREDICTION_BLOCK":
            return "Trade rejected because the market prediction layer returned BLOCK_NO_TRADE. Treat this as wait-only until prediction permission improves."
        if primary == "SCORE_BELOW_THRESHOLD":
            return "Trade setup exists, but the adaptive approval score is below the required threshold. Keep it on watch rather than executing."
        if primary == "PREDICTION_CONFLICT":
            return "Trade rejected because the prediction layer conflicts with the selected trade direction."
        if primary == "PREDICTION_WAIT_SIGNAL":
            return "Trade rejected because the prediction layer recommends waiting or reducing size until confirmation improves."
        if primary == "TREND_NOT_CONFIRMED":
            return "Trade rejected because the trend is not strong enough for this directional options setup."
        if primary == "SPREAD_LEG_VALIDATION_FAILED":
            return "Trade rejected because the proposed option legs are structurally invalid, duplicated, or collapse into the same contract. Repair strike/leg construction before POP/EV or execution."
        if reasons:
            return str(reasons[0])
        return primary.replace("_", " ").title()
