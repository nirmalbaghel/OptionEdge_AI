from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence


def _u(value: Any, default: str = "UNKNOWN") -> str:
    if value is None:
        return default
    if hasattr(value, "value"):
        value = getattr(value, "value")
    text = str(value).strip()
    return text.upper() if text else default


def _as_list(value: Any) -> List[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(x) for x in value if str(x)]
    return [str(value)] if str(value) else []


@dataclass(frozen=True)
class MarketPlaybook:
    playbook_id: str
    playbook_name: str
    market_bias: str
    volatility_context: str
    preferred_strategies: tuple[str, ...] = ()
    secondary_strategies: tuple[str, ...] = ()
    conditional_strategies: tuple[str, ...] = ()
    blocked_strategies: tuple[str, ...] = ()
    hard_blocked_strategies: tuple[str, ...] = ()
    wait_conditions: tuple[str, ...] = ()
    no_trade_conditions: tuple[str, ...] = ()
    entry_confirmation_required: tuple[str, ...] = ()
    premium_safety_rules: tuple[str, ...] = ()
    liquidity_rules: tuple[str, ...] = ()
    expiry_rules: tuple[str, ...] = ()
    oi_flow_confirmation_required: tuple[str, ...] = ()
    small_capital_rules: tuple[str, ...] = ()
    dashboard_explanation: str = ""
    rejection_explanation_template: str = ""

    def to_dict(self) -> Dict[str, Any]:
        data = asdict(self)
        # Keep JSON stable and dashboard friendly.
        for key, value in list(data.items()):
            if isinstance(value, tuple):
                data[key] = list(value)
        return data


@dataclass
class MarketPlaybookInput:
    regime: str = "UNKNOWN"
    direction: str = "NEUTRAL"
    gap_type: str = "UNKNOWN"
    opening_range_status: str = "UNKNOWN"
    time_segment: str = "UNKNOWN"
    oi_flow_state: str = "UNKNOWN"
    iv_state: str = "UNKNOWN"
    expiry_risk: str = "UNKNOWN"
    premium_risk: str = "UNKNOWN"
    data_truth_status: str = "UNKNOWN"
    event_risk: str = "UNKNOWN"
    fakeout_risk: str = "UNKNOWN"
    no_trade_risk: str = "UNKNOWN"

    def to_dict(self) -> Dict[str, str]:
        return asdict(self)


@dataclass
class MarketPlaybookDecision:
    selected_playbook: MarketPlaybook
    reason: str
    confidence: float
    inputs: MarketPlaybookInput
    secondary_playbooks: List[str] = field(default_factory=list)
    wait_conditions_triggered: List[str] = field(default_factory=list)
    no_trade_conditions_triggered: List[str] = field(default_factory=list)

    @property
    def playbook_id(self) -> str:
        return self.selected_playbook.playbook_id

    def to_dict(self) -> Dict[str, Any]:
        return {
            "selected_market_playbook": self.selected_playbook.playbook_id,
            "selected_market_playbook_name": self.selected_playbook.playbook_name,
            "selected_market_playbook_reason": self.reason,
            "playbook_confidence": round(float(self.confidence), 2),
            "playbook_inputs": self.inputs.to_dict(),
            "secondary_playbooks": list(self.secondary_playbooks),
            "preferred_strategies_from_playbook": list(self.selected_playbook.preferred_strategies),
            "secondary_strategies_from_playbook": list(self.selected_playbook.secondary_strategies),
            "conditional_strategies_from_playbook": list(self.selected_playbook.conditional_strategies),
            "blocked_strategies_from_playbook": list(self.selected_playbook.blocked_strategies),
            "hard_blocked_strategies_from_playbook": list(self.selected_playbook.hard_blocked_strategies),
            "wait_conditions_triggered": list(self.wait_conditions_triggered),
            "no_trade_conditions_triggered": list(self.no_trade_conditions_triggered),
            "dashboard_playbook_explanation": self.selected_playbook.dashboard_explanation,
            "playbook_definition": self.selected_playbook.to_dict(),
        }


class StrategyPlaybookMatrix:
    """Authoritative daily-market playbook -> strategy policy matrix.

    This is intentionally deterministic and independent from live broker state.
    Broker/executable validation still happens later through existing spread,
    risk, paper/live and controlled-live gates.
    """

    SMALL_CAPITAL_DEFAULTS = (
        "bull_call_spread", "bear_put_spread", "debit_spread_momentum",
        "bear_call_spread", "bull_put_spread", "iron_condor", "iron_fly",
    )
    RESEARCH_ONLY_BLOCKED = (
        "gamma_scalping", "synthetic_future_arbitrage", "ratio_spread",
        "expiry_pinning", "delta_neutral_short_straddle", "delta_neutral_short_strangle",
    )
    UNDEFINED_OR_MARGIN_HEAVY = (
        "delta_neutral_short_straddle", "delta_neutral_short_strangle", "ratio_spread",
        "synthetic_future_arbitrage", "gamma_scalping",
    )

    def __init__(self) -> None:
        self._playbooks: Dict[str, MarketPlaybook] = self._build()

    def all(self) -> List[MarketPlaybook]:
        return list(self._playbooks.values())

    def get(self, playbook_id: str) -> MarketPlaybook:
        return self._playbooks[playbook_id]

    def ids(self) -> List[str]:
        return list(self._playbooks.keys())

    def _build(self) -> Dict[str, MarketPlaybook]:
        P = MarketPlaybook
        rb = self.RESEARCH_ONLY_BLOCKED
        u = self.UNDEFINED_OR_MARGIN_HEAVY
        playbooks = [
            P("BULLISH_TREND_CONTINUATION", "Bullish Trend Continuation", "BULLISH", "NORMAL_VOL",
              ("bull_call_spread", "debit_spread_momentum"), ("bull_put_spread",), ("bull_put_spread",),
              ("bear_put_spread", "bear_call_spread"), rb,
              ("premium expensive", "bid/ask unsafe", "trend overextended", "no MTF confirmation"), (),
              ("MTF bullish alignment", "pullback/support hold"), ("avoid chasing inflated calls",), ("bid/ask depth ok",), ("avoid same-day decay unless strict cap",), ("bullish OI/flow preferred",), ("defined-risk debit spread first",),
              "Bullish trend continuation detected; prefer controlled bullish defined-risk spreads after confirmation.",
              "Bullish trend setup rejected because confirmation, premium, liquidity, expiry, or capital safety failed."),
            P("BEARISH_TREND_CONTINUATION", "Bearish Trend Continuation", "BEARISH", "NORMAL_VOL",
              ("bear_put_spread", "debit_spread_momentum"), ("bear_call_spread",), ("bear_call_spread",),
              ("bull_call_spread", "bull_put_spread"), rb,
              ("premium expensive", "bid/ask unsafe", "move overextended", "no MTF confirmation"), (),
              ("MTF bearish alignment", "resistance rejection or breakdown hold"), ("avoid chasing inflated puts",), ("bid/ask depth ok",), ("avoid same-day decay unless strict cap",), ("bearish OI/flow preferred",), ("defined-risk debit spread first",),
              "Bearish trend continuation detected; prefer controlled bearish defined-risk spreads after confirmation.",
              "Bearish trend setup rejected because confirmation, premium, liquidity, expiry, or capital safety failed."),
            P("GAP_UP_CONTINUATION", "Gap Up Continuation", "BULLISH", "NORMAL_VOL",
              ("bull_call_spread", "debit_spread_momentum"), ("bull_put_spread",), ("bull_put_spread",),
              ("bear_put_spread", "bear_call_spread"), rb,
              ("opening range not formed", "gap fills quickly", "premium inflated", "fakeout risk high"), (),
              ("opening range holds", "price accepts above value"), ("avoid first spike premium",), ("volume/OI support required",), ("avoid same-day gap premium chase",), ("bullish OI/flow confirms gap hold",), ("debit spread after OR hold",),
              "Gap-up continuation playbook: wait for opening range hold before bullish defined-risk spread.",
              "Gap-up continuation rejected because OR hold, premium, fakeout, or liquidity failed."),
            P("GAP_DOWN_CONTINUATION", "Gap Down Continuation", "BEARISH", "NORMAL_VOL",
              ("bear_put_spread", "debit_spread_momentum"), ("bear_call_spread",), ("bear_call_spread",),
              ("bull_call_spread", "bull_put_spread"), rb,
              ("opening range not formed", "gap fills quickly", "premium inflated", "fakeout risk high"), (),
              ("opening range breakdown/hold", "price accepts below value"), ("avoid first spike premium",), ("volume/OI support required",), ("avoid same-day gap premium chase",), ("bearish OI/flow confirms gap hold",), ("debit spread after OR breakdown",),
              "Gap-down continuation playbook: wait for opening range breakdown/hold before bearish defined-risk spread.",
              "Gap-down continuation rejected because OR breakdown, premium, fakeout, or liquidity failed."),
            P("GAP_UP_FADE", "Gap Up Fade", "BEARISH", "HIGH_VOL",
              ("bear_put_spread",), ("bear_call_spread", "debit_spread_momentum"), ("bear_call_spread",),
              ("bull_call_spread", "bull_put_spread"), rb,
              ("no failed breakout confirmation", "price still above opening range", "OI/flow bullish"), (),
              ("failed gap-up", "breakdown below OR/support"), ("wait for premium normalization",), ("liquidity confirms reversal",), ("avoid expiry-day fade chase",), ("bearish OI/flow reversal",), ("small size until reversal confirmed",),
              "Gap-up fade playbook: only bearish after clear failure/breakdown confirmation.",
              "Gap-up fade rejected because failed-breakout reversal is not confirmed."),
            P("GAP_DOWN_FADE", "Gap Down Fade", "BULLISH", "HIGH_VOL",
              ("bull_call_spread",), ("bull_put_spread", "debit_spread_momentum"), ("bull_put_spread",),
              ("bear_put_spread", "bear_call_spread"), rb,
              ("no reversal confirmation", "price still below opening range", "OI/flow bearish"), (),
              ("failed gap-down", "reclaim above OR/resistance"), ("wait for premium normalization",), ("liquidity confirms reversal",), ("avoid expiry-day fade chase",), ("bullish OI/flow reversal",), ("small size until reversal confirmed",),
              "Gap-down fade playbook: only bullish after clear reversal confirmation.",
              "Gap-down fade rejected because reversal confirmation is missing."),
            P("OPENING_RANGE_BREAKOUT_BULLISH", "Opening Range Breakout Bullish", "BULLISH", "NORMAL_VOL",
              ("bull_call_spread", "debit_spread_momentum"), ("bull_put_spread",), (),
              ("bear_put_spread", "bear_call_spread"), rb,
              ("breakout candle weak", "volume/OI not supporting", "breakout too extended", "premium too expensive"), (),
              ("OR breakout candle", "volume/OI confirmation"), ("premium must still be affordable",), ("bid/ask depth ok",), ("avoid late expiry premium chase",), ("bullish OI shift",), ("defined-risk only",),
              "Bullish opening-range breakout playbook selected; prefer bullish debit spread after confirmation.",
              "Bullish ORB rejected because breakout confirmation, premium, or liquidity failed."),
            P("OPENING_RANGE_BREAKOUT_BEARISH", "Opening Range Breakout Bearish", "BEARISH", "NORMAL_VOL",
              ("bear_put_spread", "debit_spread_momentum"), ("bear_call_spread",), (),
              ("bull_call_spread", "bull_put_spread"), rb,
              ("breakdown candle weak", "volume/OI not supporting", "breakdown too extended", "premium too expensive"), (),
              ("OR breakdown candle", "volume/OI confirmation"), ("premium must still be affordable",), ("bid/ask depth ok",), ("avoid late expiry premium chase",), ("bearish OI shift",), ("defined-risk only",),
              "Bearish opening-range breakdown playbook selected; prefer bearish debit spread after confirmation.",
              "Bearish ORB rejected because breakdown confirmation, premium, or liquidity failed."),
            P("OPENING_RANGE_FAILED_BREAKOUT", "Opening Range Failed Breakout", "WAIT", "HIGH_VOL",
              (), ("bull_call_spread", "bear_put_spread", "debit_spread_momentum"), ("bull_call_spread", "bear_put_spread"),
              ("oi_shift_breakout",), rb,
              ("fakeout unclear", "volatility unstable", "opposite confirmation pending"), ("unclear fakeout",),
              ("opposite confirmation after fakeout",), ("avoid chase premium",), ("wait for spread liquidity",), ("expiry risk must be low",), ("OI/flow must flip",), ("wait first",),
              "Opening-range failed breakout detected; chasing breakout direction is blocked until reversal confirms.",
              "Failed breakout setup rejected because reversal confirmation is still pending."),
            P("SIDEWAYS_LOW_VOL_RANGE", "Sideways Low Vol Range", "NEUTRAL", "LOW_VOL",
              ("iron_condor", "iron_fly"), ("bull_put_spread", "bear_call_spread"), ("bull_put_spread", "bear_call_spread"),
              ("bull_call_spread", "bear_put_spread", "debit_spread_momentum"), rb,
              ("range boundaries unclear", "liquidity weak"), (),
              ("clear range boundaries", "controlled width wings"), ("avoid poor credit",), ("multi-leg liquidity ok",), ("avoid event/expiry shock",), ("range OI walls stable",), ("defined-risk condor/fly only if capital-safe",),
              "Sideways low-vol range playbook; prefer defined-risk range strategies only when capital/liquidity are safe.",
              "Range setup rejected because range, liquidity, capital, or expiry safety failed."),
            P("SIDEWAYS_HIGH_IV_RANGE", "Sideways High IV Range", "NEUTRAL", "HIGH_VOL",
              ("iron_condor", "bear_call_spread", "bull_put_spread"), ("iron_fly",), ("iron_condor", "iron_fly"),
              ("long_straddle", "long_strangle"), rb + ("delta_neutral_short_straddle", "delta_neutral_short_strangle"),
              ("event risk near", "IV crush risk unclear", "spread width too risky"), (),
              ("defined range", "controlled wings", "no event shock"), ("credit must justify risk",), ("multi-leg depth ok",), ("avoid expiry-gamma shock",), ("OI range walls stable",), ("defined-risk short premium only",),
              "Sideways high-IV range playbook; defined-risk credit spreads only if risk/reward and capital are safe.",
              "High-IV range rejected because event, spread width, liquidity, or capital risk failed."),
            P("LUNCH_CHOP_NO_TRADE", "Lunch Chop No Trade", "WAIT", "NORMAL_VOL",
              (), ("bull_call_spread", "bear_put_spread", "debit_spread_momentum"), (),
              ("bull_call_spread", "bear_put_spread", "bull_put_spread", "bear_call_spread"), rb,
              ("lunch chop detected", "wait for post-lunch trend", "wait for clean breakout"), ("low-quality lunch chop",),
              ("post-lunch trend confirmation",), ("avoid theta bleed during chop",), ("avoid thin mid-session liquidity",), ("expiry decay risk increases in chop",), ("OI/flow confirmation after lunch",), ("no overtrading",),
              "Lunch chop detected; wait for post-lunch trend or clean breakout before any directional entry.",
              "Lunch chop setup blocked because the market is not offering clean edge."),
            P("POST_LUNCH_TREND_RESUMPTION", "Post-Lunch Trend Resumption", "WAIT", "NORMAL_VOL",
              ("debit_spread_momentum", "bull_call_spread", "bear_put_spread"), ("bull_put_spread", "bear_call_spread"), (),
              (), rb,
              ("trend not resumed", "liquidity fades", "premium decay high"), (),
              ("post-lunch trend resumes", "MTF confirmation"), ("premium still affordable",), ("liquidity did not fade",), ("avoid late expiry decay",), ("OI/flow confirms continuation",), ("debit spread only if momentum confirms",),
              "Post-lunch trend resumption playbook; trade only after renewed momentum confirmation.",
              "Post-lunch setup rejected because trend did not resume or premium/liquidity failed."),
            P("HIGH_VOL_BULLISH_DIRECTIONAL", "High Vol Bullish Directional", "BULLISH", "HIGH_VOL",
              ("bull_call_spread", "debit_spread_momentum"), ("bull_put_spread",), ("bull_put_spread",),
              ("bear_put_spread", "bear_call_spread", "long_straddle", "long_strangle"), rb,
              ("lunch chop", "bid/ask unsafe", "no MTF confirmation", "premium decay risk high"), (),
              ("bullish MTF confirmation", "premium controlled"), ("avoid high-vol premium chase",), ("bid/ask depth ok",), ("same-day expiry strict cap",), ("bullish OI/flow",), ("defined-risk bullish debit first",),
              "High-vol bullish directional playbook; prefer bullish defined-risk debit spread if premium/liquidity allow.",
              "High-vol bullish setup rejected because confirmation, premium, liquidity, or expiry safety failed."),
            P("HIGH_VOL_BEARISH_DIRECTIONAL", "High Vol Bearish Directional", "BEARISH", "HIGH_VOL",
              ("bear_put_spread", "debit_spread_momentum"), ("bear_call_spread",), ("bear_call_spread",),
              ("bull_call_spread", "bull_put_spread", "long_straddle", "long_strangle", "calendar_spread"), rb,
              ("lunch chop", "no OR breakdown", "premium decay high", "bid/ask unsafe"), (),
              ("bearish MTF confirmation", "premium controlled"), ("avoid high-vol put premium chase",), ("bid/ask depth ok",), ("same-day expiry strict cap",), ("bearish OI/flow",), ("defined-risk bearish debit first",),
              "High-vol bearish directional playbook; prefer bearish defined-risk debit spread if premium/liquidity allow.",
              "High-vol bearish setup rejected because confirmation, premium, liquidity, or expiry safety failed."),
            P("EVENT_RISK_WAIT", "Event Risk Wait", "WAIT", "EVENT_VOL",
              (), ("bull_call_spread", "bear_put_spread"), ("bull_call_spread", "bear_put_spread"),
              ("iron_condor", "iron_fly", "bull_put_spread", "bear_call_spread"), rb + ("delta_neutral_short_straddle", "delta_neutral_short_strangle"),
              ("event risk active", "premium/IV unreliable", "wait for event clarity"), ("event risk too high",),
              ("event passed or IV/premium safe",), ("avoid event premium trap",), ("liquidity stable after event",), ("avoid unbounded event expiry risk",), ("OI/flow after event",), ("defined-risk only after clarity",),
              "Event risk active; wait unless a defined-risk debit spread survives event/premium checks.",
              "Event-risk setup rejected because IV/premium/event uncertainty is too high."),
            P("EXPIRY_GAMMA_RISK", "Expiry Gamma Risk", "WAIT", "EXPIRY_GAMMA",
              (), ("bull_call_spread", "bear_put_spread"), ("bull_call_spread", "bear_put_spread"),
              ("iron_condor", "iron_fly", "calendar_spread"), rb + ("expiry_pinning", "gamma_scalping"),
              ("same-day expiry premium decay", "theta risk", "near-zero spread collapse risk"), ("expiry gamma unsafe for small capital",),
              ("strong movement", "strict premium cap", "spread value SL"), ("strict premium cap",), ("liquid nearest strikes only",), ("same-day hard safety",), ("gamma/OI risk acknowledged",), ("wait/no-trade by default",),
              "Expiry-gamma risk detected; small-capital mode waits by default unless a narrow debit spread is exceptionally safe.",
              "Expiry-gamma setup rejected due to same-day/theta/spread-collapse risk."),
            P("PREMIUM_DECAY_TRAP", "Premium Decay Trap", "NO_TRADE", "HIGH_VOL",
              (), ("bull_call_spread", "bear_put_spread"), (),
              ("long_straddle", "long_strangle", "bull_call_spread", "bear_put_spread", "debit_spread_momentum"), rb,
              ("wait for cheaper premium", "better entry required"), ("premium too expensive", "theta/decay risk high", "expected move insufficient"),
              ("premium repair",), ("premium must normalize",), ("executable spread must be fair",), ("avoid same-day decay",), ("OI/flow alone not enough",), ("no long premium chase",),
              "Premium decay trap detected; no long-premium chase until price/premium repairs.",
              "Premium-trap setup blocked because expected move does not justify premium/decay risk."),
            P("OI_SHIFT_BREAKOUT", "OI Shift Breakout", "WAIT", "NORMAL_VOL",
              ("bull_call_spread", "bear_put_spread", "debit_spread_momentum"), ("bull_put_spread", "bear_call_spread"), (),
              (), rb,
              ("OI shift not confirmed", "price not confirming", "liquidity weak"), (),
              ("price breakout/breakdown", "OI shift confirmation"), ("avoid premium spike after OI chase",), ("liquidity confirms breakout",), ("avoid expiry whipsaw",), ("OI shift mandatory",), ("defined-risk directional",),
              "OI-shift breakout playbook; direction is selected only after price and OI confirm together.",
              "OI-shift breakout rejected because price/OI/liquidity confirmation failed."),
            P("FAKEOUT_REVERSAL", "Fakeout Reversal", "WAIT", "HIGH_VOL",
              (), ("bull_call_spread", "bear_put_spread", "debit_spread_momentum"), ("bull_call_spread", "bear_put_spread"),
              ("oi_shift_breakout",), rb,
              ("reversal confirmation pending", "fakeout detected"), (),
              ("opposite-direction confirmation",), ("avoid fakeout premium spike",), ("liquidity normalizes",), ("avoid late expiry fakeout",), ("OI/flow flips",), ("wait for reversal",),
              "Fakeout reversal playbook; wait for opposite confirmation and block chasing the failed direction.",
              "Fakeout reversal rejected because confirmation is pending."),
            P("NO_TRADE_UNSAFE_MARKET", "No Trade Unsafe Market", "NO_TRADE", "NORMAL_VOL",
              (), (), (), tuple(self.SMALL_CAPITAL_DEFAULTS), tuple(set(rb + u)),
              (), ("data truth unsafe", "broker truth unsafe", "liquidity unsafe", "spread truth unavailable", "capital unsafe", "event risk too high", "market unclear"),
              (), (), (), (), (), ("hard block execution",),
              "Unsafe market/system state detected; all execution is hard-blocked.",
              "No-trade unsafe market hard block."),
            P("UNKNOWN_MARKET_PLAYBOOK", "Unknown Market Playbook", "WAIT", "NORMAL_VOL",
              (), tuple(self.SMALL_CAPITAL_DEFAULTS), (), (), rb,
              ("unknown condition", "generic ranking disabled"), ("unknown market playbook",),
              ("explicit classifier clarity required",), (), (), (), (), ("wait until market condition is classified",),
              "Market condition is unknown; system must not silently fall back to generic ranking.",
              "Unknown playbook blocked silent generic strategy ranking."),
        ]
        return {p.playbook_id: p for p in playbooks}


class MarketPlaybookClassifier:
    """Professional daily-market playbook classifier.

    It intentionally uses normalized coarse inputs so it can be exercised by
    deterministic scenario tests without broker calls or synthetic execution data.
    """

    def __init__(self, matrix: StrategyPlaybookMatrix | None = None) -> None:
        self.matrix = matrix or StrategyPlaybookMatrix()

    def from_runtime(self, *, regime: Any, chart: Any, market: Any = None, chain: Any = None,
                     volatility_report: Any = None, prediction: Mapping[str, Any] | None = None,
                     professional_context: Any = None) -> MarketPlaybookInput:
        prediction = dict(prediction or {})
        metadata: Dict[str, Any] = {}
        for obj in (market, chain, chart):
            try:
                metadata.update((getattr(obj, "metadata", {}) or {}))
            except Exception:
                pass
        regime_name = _u(getattr(regime, "primary_regime", regime))
        direction = _u(getattr(chart, "final_direction", prediction.get("market_move_bias", "NEUTRAL")), "NEUTRAL")
        gap_type = _u(metadata.get("gap_type") or prediction.get("gap_type") or metadata.get("gap_behavior") or "UNKNOWN")
        opening_range = _u(metadata.get("opening_range_status") or prediction.get("opening_range_status") or metadata.get("or_status") or "UNKNOWN")
        time_segment = _u(getattr(regime, "time_segment", None) or metadata.get("time_segment") or "UNKNOWN")
        oi_flow = _u(metadata.get("oi_flow_state") or metadata.get("order_flow_bias") or prediction.get("oi_flow_state") or "UNKNOWN")
        iv_state = _u(metadata.get("iv_state") or getattr(volatility_report, "iv_state", None) or getattr(volatility_report, "regime", None) or prediction.get("iv_state") or regime_name)
        expiry_risk = _u(metadata.get("expiry_risk") or prediction.get("expiry_risk") or metadata.get("expiry_risk_level") or "UNKNOWN")
        premium_risk = _u(prediction.get("premium_decay_risk") or metadata.get("premium_risk") or metadata.get("premium_decay_risk") or "UNKNOWN")
        data_truth = _u(metadata.get("data_truth_status") or metadata.get("data_status") or "SAFE")
        event_risk = _u(prediction.get("event_risk") or metadata.get("event_risk") or metadata.get("news_event_risk") or "UNKNOWN")
        fakeout = _u(prediction.get("fakeout_risk") or metadata.get("fakeout_risk") or "UNKNOWN")
        no_trade = _u(prediction.get("no_trade_risk") or metadata.get("no_trade_risk") or "UNKNOWN")
        return MarketPlaybookInput(regime_name, direction, gap_type, opening_range, time_segment, oi_flow, iv_state, expiry_risk, premium_risk, data_truth, event_risk, fakeout, no_trade)

    def classify(self, inputs: MarketPlaybookInput) -> MarketPlaybookDecision:
        r, d = inputs.regime, inputs.direction
        g, ors = inputs.gap_type, inputs.opening_range_status
        t = inputs.time_segment
        oi = inputs.oi_flow_state
        iv = inputs.iv_state
        exp = inputs.expiry_risk
        prem = inputs.premium_risk
        data = inputs.data_truth_status
        event = inputs.event_risk
        fakeout = inputs.fakeout_risk
        no_trade = inputs.no_trade_risk
        wait: List[str] = []
        nt: List[str] = []
        secondary: List[str] = []

        def dec(pid: str, reason: str, conf: float = 72.0) -> MarketPlaybookDecision:
            pb = self.matrix.get(pid)
            return MarketPlaybookDecision(pb, reason, conf, inputs, secondary, wait + list(pb.wait_conditions[:2]), nt + list(pb.no_trade_conditions[:2]))

        unsafe_tokens = {"UNSAFE", "STALE", "ERROR", "BLOCK", "FAILED"}
        high_tokens = {"HIGH", "VERY_HIGH", "EXTREME", "YES", "ACTIVE"}
        bullish_oi = {"BULLISH", "CALL_UNWINDING", "PUT_WRITING", "BULLISH_SHIFT"}
        bearish_oi = {"BEARISH", "PUT_UNWINDING", "CALL_WRITING", "BEARISH_SHIFT"}

        if any(tok in data for tok in unsafe_tokens) or r == "NO_TRADE" or no_trade in {"HIGH", "VERY_HIGH", "EXTREME"}:
            nt.append("data/no-trade risk unsafe")
            return dec("NO_TRADE_UNSAFE_MARKET", "Data truth, regime, or no-trade risk hard-blocked strategy selection.", 95)
        if prem in {"HIGH", "VERY_HIGH", "EXTREME"} and ("EXPIRY" in exp or "SAME_DAY" in exp or r in {"EXPIRY_GAMMA", "HIGH_VOL"}):
            nt.append("premium decay trap")
            return dec("PREMIUM_DECAY_TRAP", "Premium/theta risk is too high for long-premium chase.", 90)
        if r == "EVENT_RISK" or event in high_tokens:
            wait.append("event risk active")
            return dec("EVENT_RISK_WAIT", "High-impact event risk requires wait/defined-risk-only handling.", 88)
        if r == "EXPIRY_GAMMA" or "EXPIRY_GAMMA" in exp or "SAME_DAY" in exp:
            wait.append("expiry gamma risk")
            return dec("EXPIRY_GAMMA_RISK", "Expiry gamma/theta risk requires small-capital safety first.", 88)
        if "LUNCH" in t and r in {"CHOPPY", "SIDEWAYS", "HIGH_VOL"}:
            wait.append("lunch chop")
            return dec("LUNCH_CHOP_NO_TRADE", "Lunch chop detected; wait for post-lunch trend or clean breakout.", 86)
        if fakeout in {"HIGH", "VERY_HIGH", "EXTREME"} or "FAKEOUT" in ors or "FAILED" in ors:
            wait.append("fakeout/reversal confirmation pending")
            if "FAILED_BREAKOUT" in ors or "OPENING" in ors or "OR" in ors:
                return dec("OPENING_RANGE_FAILED_BREAKOUT", "Opening-range failed breakout detected; block chase and wait for reversal confirmation.", 84)
            return dec("FAKEOUT_REVERSAL", "Fakeout risk detected; wait for opposite-direction confirmation.", 82)
        if "GAP_UP" in g or g == "GAPUP":
            if any(x in ors for x in ("FAILED", "BREAKDOWN", "FADE", "BELOW")) or d == "BEARISH":
                return dec("GAP_UP_FADE", "Gap-up failed or bearish reversal context detected.", 84)
            return dec("GAP_UP_CONTINUATION", "Gap-up context favors continuation only after opening range holds.", 83)
        if "GAP_DOWN" in g or g == "GAPDOWN":
            if any(x in ors for x in ("FAILED", "RECLAIM", "FADE", "ABOVE")) or d == "BULLISH":
                return dec("GAP_DOWN_FADE", "Gap-down failed or bullish reversal context detected.", 84)
            return dec("GAP_DOWN_CONTINUATION", "Gap-down context favors continuation only after opening range confirms.", 83)
        if "BREAKOUT" in ors or r == "BREAKOUT":
            if d == "BULLISH":
                return dec("OPENING_RANGE_BREAKOUT_BULLISH", "Bullish opening-range/breakout context selected.", 84)
            if d == "BEARISH":
                return dec("OPENING_RANGE_BREAKOUT_BEARISH", "Bearish opening-range/breakdown context selected.", 84)
        if "OI" in oi or oi in bullish_oi or oi in bearish_oi or "SHIFT" in oi:
            if d in {"BULLISH", "BEARISH"}:
                return dec("OI_SHIFT_BREAKOUT", "OI/flow shift requires price confirmation with defined-risk directional strategy.", 78)
        if r == "HIGH_VOL":
            if d == "BULLISH":
                return dec("HIGH_VOL_BULLISH_DIRECTIONAL", "High-volatility bullish directional context selected.", 82)
            if d == "BEARISH":
                return dec("HIGH_VOL_BEARISH_DIRECTIONAL", "High-volatility bearish directional context selected.", 82)
            wait.append("high-vol direction unclear")
            return dec("NO_TRADE_UNSAFE_MARKET", "High volatility without clear direction is unsafe for small-capital execution.", 80)
        if r == "TREND_UP" or d == "BULLISH":
            if "POST" in t and "LUNCH" in t:
                secondary.append("BULLISH_TREND_CONTINUATION")
                return dec("POST_LUNCH_TREND_RESUMPTION", "Post-lunch bullish trend resumption candidate.", 76)
            return dec("BULLISH_TREND_CONTINUATION", "Bullish trend continuation context selected.", 78)
        if r == "TREND_DOWN" or d == "BEARISH":
            if "POST" in t and "LUNCH" in t:
                secondary.append("BEARISH_TREND_CONTINUATION")
                return dec("POST_LUNCH_TREND_RESUMPTION", "Post-lunch bearish trend resumption candidate.", 76)
            return dec("BEARISH_TREND_CONTINUATION", "Bearish trend continuation context selected.", 78)
        if r == "LOW_VOL" or (r == "SIDEWAYS" and iv in {"LOW", "LOW_VOL"}):
            return dec("SIDEWAYS_LOW_VOL_RANGE", "Sideways low-volatility range context selected.", 78)
        if r == "SIDEWAYS" and (iv in {"HIGH", "HIGH_VOL"} or prem in {"MEDIUM", "HIGH"}):
            return dec("SIDEWAYS_HIGH_IV_RANGE", "Sideways high-IV range context selected.", 76)
        if r == "SIDEWAYS":
            return dec("SIDEWAYS_LOW_VOL_RANGE", "Sideways range context selected with conservative low-vol playbook.", 72)
        wait.append("unknown condition")
        return dec("UNKNOWN_MARKET_PLAYBOOK", "Market condition did not match a known professional playbook; no silent generic fallback.", 60)


class PlaybookStrategySelector:
    """Apply playbook policy to candidates while preserving full audit matrix."""

    def __init__(self, matrix: StrategyPlaybookMatrix | None = None) -> None:
        self.matrix = matrix or StrategyPlaybookMatrix()

    def apply(self, candidates: Sequence[Any], decision: MarketPlaybookDecision) -> List[Any]:
        playbook = decision.selected_playbook
        pref = list(playbook.preferred_strategies)
        sec = list(playbook.secondary_strategies)
        cond = list(playbook.conditional_strategies)
        blocked = set(playbook.blocked_strategies)
        hard = set(playbook.hard_blocked_strategies)
        no_trade_playbook = playbook.market_bias in {"NO_TRADE", "WAIT"} and playbook.playbook_id in {
            "NO_TRADE_UNSAFE_MARKET", "UNKNOWN_MARKET_PLAYBOOK", "LUNCH_CHOP_NO_TRADE", "PREMIUM_DECAY_TRAP", "EVENT_RISK_WAIT", "EXPIRY_GAMMA_RISK"
        }
        priority = {name: idx + 1 for idx, name in enumerate(pref)}
        priority.update({name: 50 + idx for idx, name in enumerate(sec) if name not in priority})
        priority.update({name: 90 + idx for idx, name in enumerate(cond) if name not in priority})
        out: List[Any] = []
        for c in candidates:
            name = str(getattr(getattr(c, "profile", None), "name", "UNKNOWN"))
            c.score_breakdown["playbook_id"] = playbook.playbook_id
            c.score_breakdown["playbook_rank"] = priority.get(name, 999)
            c.score_breakdown["playbook_preferred"] = name in pref
            c.score_breakdown["playbook_secondary"] = name in sec
            c.score_breakdown["playbook_conditional"] = name in cond
            c.score_breakdown["playbook_blocked"] = name in blocked
            c.score_breakdown["playbook_hard_blocked"] = name in hard
            c.score_breakdown["playbook_market_bias"] = playbook.market_bias
            if name in pref:
                c.score = float(c.score or 0.0) + 14.0
                c.reasons.append(f"Playbook {playbook.playbook_id} prefers {name}.")
            elif name in sec:
                c.score = float(c.score or 0.0) + 7.0
                c.reasons.append(f"Playbook {playbook.playbook_id} allows {name} as secondary.")
            elif name in cond:
                c.score = float(c.score or 0.0) + 3.0
                c.reasons.append(f"Playbook {playbook.playbook_id} allows {name} only conditionally.")
            if no_trade_playbook and name not in pref:
                c.score_breakdown["wait_condition_reason"] = "; ".join(decision.wait_conditions_triggered[:4])
                c.score_breakdown["no_trade_condition_reason"] = "; ".join(decision.no_trade_conditions_triggered[:4])
            if name in blocked or name in hard or (no_trade_playbook and playbook.playbook_id in {"NO_TRADE_UNSAFE_MARKET", "UNKNOWN_MARKET_PLAYBOOK", "PREMIUM_DECAY_TRAP"}):
                if name in hard:
                    reason = "PLAYBOOK_HARD_BLOCKED_STRATEGY"
                elif name in blocked:
                    reason = "PLAYBOOK_BLOCKED_STRATEGY"
                else:
                    reason = "PLAYBOOK_WAIT_OR_NO_TRADE"
                c.eligibility_status = "REJECTED_BEFORE_SCORING"
                c.rejection_stage = "MARKET_PLAYBOOK"
                c.rejection_severity = "BLOCK"
                c.primary_reject_reason = reason
                c.human_explanation = f"{reason}: {name} is not executable under {playbook.playbook_id}. {playbook.dashboard_explanation}"
                c.score_breakdown["blocked_by_playbook_reason"] = c.human_explanation
                c.score = min(float(c.score or 0.0), 44.0)
            out.append(c)
        return sorted(out, key=lambda c: (
            c.score_breakdown.get("playbook_rank", 999),
            1 if str(getattr(c, "eligibility_status", "")).upper() in {"REJECTED_BEFORE_SCORING", "NOT_EXECUTABLE", "RESEARCH_ONLY"} else 0,
            -float(getattr(c, "score", 0.0) or 0.0),
        ))
