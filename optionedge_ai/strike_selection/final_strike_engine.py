from __future__ import annotations
from datetime import datetime, date, time
from typing import List, Dict, Any, Tuple

from optionedge_ai.contracts.enums import OptionType, TransactionType
from optionedge_ai.contracts.models import OptionChainSnapshot, OptionLeg, StrikeSelectionResult, StrategyProfile
from optionedge_ai.greeks.black_scholes import BlackScholesEngine
from optionedge_ai.greeks.implied_volatility_solver import ImpliedVolatilitySolver


class FinalStrikeEngine:
    """Production-oriented deterministic strike optimizer.

    Uses ATM, liquidity quality, bid/ask midpoint, OI walls, delta proxy and
    strategy-specific payoff intent. It never guesses broker symbols; that is
    handled later by the broker resolver.
    """

    def __init__(self, risk_free_rate: float = 0.065, fallback_iv: float = 0.18) -> None:
        self.bs = BlackScholesEngine()
        self.iv_solver = ImpliedVolatilitySolver()
        self.risk_free_rate = risk_free_rate
        self.fallback_iv = fallback_iv

    def select(self, strategy: StrategyProfile, chain: OptionChainSnapshot, lot_size: int = 15) -> StrikeSelectionResult:
        strikes = sorted([float(r["strike"]) for r in chain.strikes if "strike" in r])
        if not strikes:
            atm = round(chain.spot_price / 100) * 100
            strikes = [atm - 200, atm - 100, atm, atm + 100, atm + 200]
        atm = chain.atm_strike or min(strikes, key=lambda x: abs(x - chain.spot_price))
        step = self._infer_step(strikes)
        expiry = chain.expiry
        name = strategy.name
        q = lot_size
        rejected: List[Dict[str, Any]] = []

        def valid(k: float, opt: OptionType) -> bool:
            row = self._row(chain, k)
            if not row:
                rejected.append({"strike": k, "type": opt.value, "reason": "missing row"})
                return False
            side = "ce" if opt == OptionType.CE else "pe"
            if float(row.get(f"{side}_quality") or row.get("quality") or 0) < 35:
                rejected.append({"strike": k, "type": opt.value, "reason": "weak liquidity/quality"})
                return False
            return True

        def leg(k: float, opt: OptionType, tx: TransactionType) -> OptionLeg:
            k = self._nearest_available(k, strikes)
            if not valid(k, opt):
                # still return a leg but risk layer can block if quality is poor
                pass
            return self._attach_reference_price(OptionLeg(chain.instrument, expiry, k, opt, tx, q), chain)

        otm_call = self._choose_otm(strikes, atm + step, OptionType.CE, chain)
        far_call = self._choose_otm(strikes, otm_call + step, OptionType.CE, chain)
        otm_put = self._choose_otm(strikes, atm - step, OptionType.PE, chain)
        far_put = self._choose_otm(strikes, otm_put - step, OptionType.PE, chain)

        if name in {"long_straddle", "gamma_scalping"}:
            legs = [leg(atm, OptionType.CE, TransactionType.BUY), leg(atm, OptionType.PE, TransactionType.BUY)]
        elif name == "long_strangle":
            legs = [leg(otm_call, OptionType.CE, TransactionType.BUY), leg(otm_put, OptionType.PE, TransactionType.BUY)]
        elif name in {"iron_condor", "delta_neutral_short_strangle"}:
            legs = [leg(otm_call, OptionType.CE, TransactionType.SELL), leg(far_call, OptionType.CE, TransactionType.BUY), leg(otm_put, OptionType.PE, TransactionType.SELL), leg(far_put, OptionType.PE, TransactionType.BUY)]
        elif name in {"delta_neutral_short_straddle", "iron_fly"}:
            legs = [leg(atm, OptionType.CE, TransactionType.SELL), leg(far_call, OptionType.CE, TransactionType.BUY), leg(atm, OptionType.PE, TransactionType.SELL), leg(far_put, OptionType.PE, TransactionType.BUY)]
        elif name == "bull_call_spread":
            legs = [leg(atm, OptionType.CE, TransactionType.BUY), leg(otm_call, OptionType.CE, TransactionType.SELL)]
        elif name in {"debit_spread_momentum", "oi_shift_breakout"}:
            # Flexible directional strategies must respect the current chart/regime bias.
            # Earlier versions always built a CE debit spread, even in TREND_DOWN,
            # which created weak/contradictory RR and repeated rejections.
            direction = str((chain.metadata or {}).get("chart_direction") or (chain.metadata or {}).get("regime_direction") or "").upper()
            if direction == "BEARISH":
                legs = [leg(atm, OptionType.PE, TransactionType.BUY), leg(otm_put, OptionType.PE, TransactionType.SELL)]
            else:
                legs = [leg(atm, OptionType.CE, TransactionType.BUY), leg(otm_call, OptionType.CE, TransactionType.SELL)]
        elif name == "bear_put_spread":
            legs = [leg(atm, OptionType.PE, TransactionType.BUY), leg(otm_put, OptionType.PE, TransactionType.SELL)]
        elif name == "bull_put_spread":
            legs = [leg(otm_put, OptionType.PE, TransactionType.SELL), leg(far_put, OptionType.PE, TransactionType.BUY)]
        elif name == "bear_call_spread":
            legs = [leg(otm_call, OptionType.CE, TransactionType.SELL), leg(far_call, OptionType.CE, TransactionType.BUY)]
        elif name == "calendar_spread":
            # Near short + next-expiry long at same strike. If the chain does not
            # provide a next expiry the risk gate will block live use; we still
            # retain explicit calendar structure instead of disguising it as a
            # debit spread.
            near = chain.expiry
            nxt = str((chain.metadata or {}).get("next_expiry") or (chain.metadata or {}).get("far_expiry") or "NEXT_EXPIRY_REQUIRED")
            short_near = leg(atm, OptionType.CE, TransactionType.SELL)
            long_far = leg(atm, OptionType.CE, TransactionType.BUY)
            long_far = OptionLeg(long_far.instrument, nxt, long_far.strike, long_far.option_type, long_far.transaction, long_far.quantity, long_far.price, long_far.delta, long_far.gamma, long_far.theta, long_far.vega, long_far.tradingsymbol, long_far.exchange, long_far.instrument_token, long_far.lot_size)
            legs = [short_near, long_far]
            if nxt == "NEXT_EXPIRY_REQUIRED":
                rejected.append({"strategy": name, "reason": "calendar spread requires next_expiry metadata for live execution"})
        elif name == "ratio_spread":
            # Professional 1x2 call-ratio structure. It remains marked COMPLEX
            # and must pass margin/naked-risk gates; no more silent conversion to
            # a basic spread.
            buy = leg(atm, OptionType.CE, TransactionType.BUY)
            sell = leg(otm_call, OptionType.CE, TransactionType.SELL)
            sell = OptionLeg(sell.instrument, sell.expiry, sell.strike, sell.option_type, sell.transaction, q * 2, sell.price, sell.delta, sell.gamma, sell.theta, sell.vega, sell.tradingsymbol, sell.exchange, sell.instrument_token, sell.lot_size)
            legs = [buy, sell]
            rejected.append({"strategy": name, "risk_note": "1x2 ratio spread: requires margin, max-loss and naked-tail approval"})
        elif name == "backspread":
            # Convex 1x2 backspread: sell near ATM, buy two farther OTM options.
            direction = str((chain.metadata or {}).get("chart_direction") or (chain.metadata or {}).get("regime_direction") or "BULLISH").upper()
            if direction == "BEARISH":
                short = leg(atm, OptionType.PE, TransactionType.SELL)
                long = leg(otm_put, OptionType.PE, TransactionType.BUY)
            else:
                short = leg(atm, OptionType.CE, TransactionType.SELL)
                long = leg(otm_call, OptionType.CE, TransactionType.BUY)
            long = OptionLeg(long.instrument, long.expiry, long.strike, long.option_type, long.transaction, q * 2, long.price, long.delta, long.gamma, long.theta, long.vega, long.tradingsymbol, long.exchange, long.instrument_token, long.lot_size)
            legs = [short, long]
        elif name == "synthetic_future_arbitrage":
            # Put-call parity synthetic: long call + short put at same strike.
            # Basis/futures comparison is handled by suitability/edge gates.
            legs = [leg(atm, OptionType.CE, TransactionType.BUY), leg(atm, OptionType.PE, TransactionType.SELL)]
            rejected.append({"strategy": name, "risk_note": "synthetic future requires basis, margin, and hedge approval"})
        elif name == "expiry_pinning":
            # Pinning is expressed as a narrow defined-risk iron fly around max
            # pain/ATM, not a directional debit-spread substitute.
            pin = self._nearest_available(float(chain.max_pain or atm), strikes)
            legs = [leg(pin, OptionType.CE, TransactionType.SELL), leg(far_call, OptionType.CE, TransactionType.BUY), leg(pin, OptionType.PE, TransactionType.SELL), leg(far_put, OptionType.PE, TransactionType.BUY)]
        elif name == "vrp_harvesting":
            # Defined-risk short-volatility premium harvesting; uses iron condor
            # shell so tail loss is bounded and measurable.
            legs = [leg(otm_call, OptionType.CE, TransactionType.SELL), leg(far_call, OptionType.CE, TransactionType.BUY), leg(otm_put, OptionType.PE, TransactionType.SELL), leg(far_put, OptionType.PE, TransactionType.BUY)]
        else:
            legs = [leg(atm, OptionType.CE, TransactionType.BUY), leg(otm_call, OptionType.CE, TransactionType.SELL)]
        return StrikeSelectionResult(name, expiry, legs, chain.liquidity_score, chain.spread_score, f"ATM={atm}, step={step}, OI walls CE={chain.ce_oi_wall}, PE={chain.pe_oi_wall}", rejected)

    def _attach_reference_price(self, leg: OptionLeg, chain: OptionChainSnapshot) -> OptionLeg:
        side = "ce" if leg.option_type == OptionType.CE else "pe"
        row = self._row(chain, leg.strike) or {}
        bid = float(row.get(f"{side}_bid") or 0)
        ask = float(row.get(f"{side}_ask") or 0)
        ltp = float(row.get(f"{side}_ltp") or 0)
        ref = (bid + ask) / 2 if bid > 0 and ask > 0 else ltp if ltp > 0 else None
        iv = self._estimate_iv(chain.spot_price, leg.strike, ref, leg.option_type, chain.expiry)
        t = self._time_to_expiry(chain.expiry)
        greeks = self.bs.greeks(chain.spot_price, leg.strike, t, self.risk_free_rate, iv, leg.option_type)
        return leg.with_price_and_greeks(round(ref, 2) if ref else None, round(greeks.delta, 4), round(greeks.gamma, 8), round(greeks.theta, 4), round(greeks.vega, 4))

    def _estimate_iv(self, spot: float, strike: float, price: float | None, opt: OptionType, expiry: str) -> float:
        if not price or price <= 0:
            return self.fallback_iv
        try:
            return max(0.03, min(2.5, self.iv_solver.solve(price, spot, strike, self._time_to_expiry(expiry), self.risk_free_rate, opt)))
        except Exception:
            return self.fallback_iv

    def _time_to_expiry(self, expiry: str) -> float:
        if expiry == "NEAREST_WEEKLY" or not expiry:
            return max(1 / 365, 3 / 365)
        try:
            exp_date = datetime.fromisoformat(str(expiry)[:10]).date()
        except Exception:
            return max(1 / 365, 3 / 365)
        exp_dt = datetime.combine(exp_date, time(15, 30))
        seconds = max(3600, (exp_dt - datetime.now()).total_seconds())
        return seconds / (365.0 * 24 * 3600)

    def _row(self, chain: OptionChainSnapshot, strike: float) -> Dict[str, Any] | None:
        for row in chain.strikes:
            if abs(float(row.get("strike", -1)) - float(strike)) < 0.01:
                return row
        return None

    def _choose_otm(self, strikes: List[float], desired: float, opt: OptionType, chain: OptionChainSnapshot) -> float:
        candidates = [s for s in strikes if (s >= desired if opt == OptionType.CE else s <= desired)] or strikes
        scored = []
        side = "ce" if opt == OptionType.CE else "pe"
        for s in candidates:
            row = self._row(chain, s) or {}
            quality = float(row.get(f"{side}_quality") or row.get("quality") or 0)
            dist_penalty = abs(s - desired) / max(1.0, chain.spot_price) * 100
            oi = float(row.get(f"{side}_oi") or 0)
            scored.append((quality + min(20, oi / 100000) - dist_penalty, s))
        return max(scored)[1]

    def _nearest_available(self, desired: float, strikes: List[float]) -> float:
        return min(strikes, key=lambda x: abs(x - desired))

    def _infer_step(self, strikes: List[float]) -> int:
        diffs = sorted({int(abs(strikes[i] - strikes[i - 1])) for i in range(1, len(strikes)) if strikes[i] != strikes[i - 1]})
        return diffs[0] if diffs else 100
