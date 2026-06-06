from __future__ import annotations

from statistics import mean
from typing import Any, Iterable

from .zone_models import SupplyDemandZone, ZoneConfig, ZoneIntelligenceResult
from .zone_strength_scorer import ZoneStrengthScorer
from .zone_reaction_classifier import ZoneReactionClassifier
from .zone_trade_context_builder import ZoneTradeContextBuilder


def _safe_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, "", "None", "null"):
            return default
        return float(value)
    except Exception:
        return default


def _first(row: dict[str, Any], *keys: str, default: Any = "") -> Any:
    for key in keys:
        value = row.get(key)
        if value not in (None, "", "None", "null"):
            return value
    return default


def _normalize_candles(candles: Iterable[Any] | None) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for item in list(candles or []):
        if hasattr(item, "to_dict"):
            item = item.to_dict()
        elif not isinstance(item, dict):
            item = {k: getattr(item, k, None) for k in ("timestamp", "open", "high", "low", "close", "volume")}
        row = dict(item)
        o = _safe_float(_first(row, "open", "o"))
        h = _safe_float(_first(row, "high", "h"))
        l = _safe_float(_first(row, "low", "l"))
        c = _safe_float(_first(row, "close", "c", "ltp", "price"))
        if h <= 0 or l <= 0 or c <= 0 or h < l:
            continue
        out.append({
            "timestamp": str(_first(row, "timestamp", "time", "date", "candle_time", default="")),
            "open": o,
            "high": h,
            "low": l,
            "close": c,
            "volume": _safe_float(_first(row, "volume", "vol", default=0.0)),
        })
    out.sort(key=lambda r: str(r.get("timestamp") or ""))
    return out


class SupplyDemandZoneEngine:
    """Non-repainting price-action supply/demand zone detector.

    The engine only uses the candle sequence handed to it. In replay this means
    callers pass candles available at that replay timestamp, so no future candle
    is consumed by the detector.
    """

    def __init__(self, config: ZoneConfig | None = None) -> None:
        self.config = config or ZoneConfig()
        self.strength_scorer = ZoneStrengthScorer(self.config)
        self.reaction_classifier = ZoneReactionClassifier(self.config)
        self.trade_context_builder = ZoneTradeContextBuilder(self.config)

    def analyze(self, candles_by_timeframe: dict[str, Iterable[Any]] | Iterable[Any] | None, *, symbol: str = "", current_price: float | None = None) -> ZoneIntelligenceResult:
        if not candles_by_timeframe:
            return self._insufficient(symbol, "No candle data available for supply/demand zones")
        if not isinstance(candles_by_timeframe, dict):
            candles_by_timeframe = {"5m": candles_by_timeframe}

        all_zones: list[SupplyDemandZone] = []
        last_price = _safe_float(current_price, 0.0)
        source_time = ""
        for tf in tuple(getattr(self.config, "timeframes", ("30m", "15m", "5m", "3m", "1m"))):
            candles = _normalize_candles(candles_by_timeframe.get(tf))
            if len(candles) < 8:
                continue
            if not last_price:
                last_price = _safe_float(candles[-1].get("close"))
            source_time = str(candles[-1].get("timestamp") or source_time)
            all_zones.extend(self._detect_timeframe(candles, tf, symbol or "UNKNOWN", last_price))

        if not all_zones:
            return self._insufficient(symbol, "No institutional displacement/base zone found in provided candles", source_time=source_time)

        # Prefer valid, fresh, stronger and closer zones.
        valid_zones = [z for z in all_zones if z.validity_status == "VALID"] or all_zones
        demands = [z for z in valid_zones if z.zone_type == "DEMAND" and z.lower <= last_price]
        supplies = [z for z in valid_zones if z.zone_type == "SUPPLY" and z.upper >= last_price]
        nearest_demand = min(demands, key=lambda z: abs(last_price - z.upper), default=None)
        nearest_supply = min(supplies, key=lambda z: abs(z.lower - last_price), default=None)
        for z in valid_zones:
            context = self.trade_context_builder.build(current_price=last_price, nearest_demand=nearest_demand, nearest_supply=nearest_supply, selected=z)
            z.target = context.get("zone_target")
            z.rr_to_opposite_zone = context.get("zone_rr")
            z.poor_rr_warning = context.get("poor_rr_warning") or ""
            z.entry_quality_impact = context.get("entry_quality_impact") or "NEUTRAL"
            z.target_quality_impact = context.get("target_quality_impact") or "UNKNOWN"
            z.stop_invalidation_reference = context.get("stop_invalidation_reference")

        price_location = self._price_location(last_price, nearest_demand, nearest_supply)
        selected = nearest_demand if price_location in {"AT_DEMAND", "ABOVE_DEMAND"} else nearest_supply if nearest_supply else nearest_demand
        strength = round(float(selected.strength), 2) if selected else 0.0
        rr = selected.rr_to_opposite_zone if selected else None
        impact = "NEUTRAL"
        warnings: list[str] = []
        reasons: list[str] = []
        if selected:
            impact = selected.decision_impact
            reasons.append(f"{selected.zone_type} zone {selected.zone_state or selected.validity_status}, reaction={selected.zone_reaction}, strength={strength}, freshness={selected.freshness}")
            if rr is not None and rr < self.config.min_rr_to_opposite_zone:
                warnings.append(selected.poor_rr_warning or "Zone RR to opposite zone is poor; entry requires stronger confirmation")
                impact = "REDUCE_CONFIDENCE"
        return ZoneIntelligenceResult(
            symbol=symbol or "UNKNOWN",
            status="OK",
            data_quality="OK",
            nearest_demand_zone=nearest_demand.to_dict() if nearest_demand else None,
            nearest_supply_zone=nearest_supply.to_dict() if nearest_supply else None,
            price_location=price_location,
            zone_state=selected.zone_state if selected else "NO_NEAR_ZONE",
            zone_strength=strength,
            zone_freshness=selected.freshness if selected else "UNKNOWN",
            retest_count=selected.retest_count if selected else 0,
            zone_flip_status=selected.flip_status if selected else "NONE",
            zone_target=selected.target if selected else None,
            zone_invalidation=selected.invalidation if selected else None,
            zone_rr=rr,
            zone_decision_impact=impact,
            zones=[z.to_dict() for z in sorted(valid_zones, key=lambda z: z.strength, reverse=True)[:12]],
            warnings=warnings,
            reasons=reasons,
            no_lookahead_source_time=source_time,
        )

    def _detect_timeframe(self, candles: list[dict[str, Any]], timeframe: str, symbol: str, current_price: float) -> list[SupplyDemandZone]:
        ranges = [max(0.01, c["high"] - c["low"]) for c in candles[-60:]]
        atr = mean(ranges[-20:]) if ranges else 1.0
        zones: list[SupplyDemandZone] = []
        for i in range(3, len(candles)):
            prev = candles[max(0, i - int(getattr(self.config, "max_base_candles", self.config.base_max_candles))): i]
            c = candles[i]
            rng = max(0.01, c["high"] - c["low"])
            body = abs(c["close"] - c["open"])
            displacement = body / rng >= self.config.displacement_body_ratio and rng >= atr * self.config.displacement_range_atr_mult
            if not displacement:
                continue
            base_high = max(p["high"] for p in prev)
            base_low = min(p["low"] for p in prev)
            base_range = max(0.01, base_high - base_low)
            compact_base = base_range <= atr * 1.35
            if not compact_base:
                continue
            zone_type = "DEMAND" if c["close"] > c["open"] and c["close"] > base_high else "SUPPLY" if c["close"] < c["open"] and c["close"] < base_low else ""
            if not zone_type:
                continue
            candles_after = candles[i + 1:]
            retests, invalidated, flipped = self._zone_retests(candles_after, zone_type, base_low, base_high)
            score_parts = self.strength_scorer.score(displacement_candle=c, base_candles=prev, atr=atr, retest_count=retests, invalidated=invalidated, flipped=flipped)
            strength = float(score_parts["score"])
            if strength < self.config.min_zone_strength:
                continue
            freshness = "FRESH" if retests == 0 else "TESTED" if retests <= self.config.max_retests_for_fresh else "WEAK_RETESTED"
            validity = "INVALID" if invalidated else "VALID"
            flip_status = "FLIPPED" if flipped else "NONE"
            invalidation = base_low if zone_type == "DEMAND" else base_high
            temp_zone = SupplyDemandZone(
                zone_id=f"{symbol}-{timeframe}-{zone_type}-{i}-{str(prev[0].get('timestamp') or i)}",
                symbol=symbol, timeframe=timeframe, zone_type=zone_type,
                origin_time=str(prev[0].get("timestamp") or ""), source_time=str(c.get("timestamp") or ""),
                upper=round(base_high, 2), lower=round(base_low, 2), midpoint=round((base_high + base_low) / 2, 2),
                strength=round(strength, 2), freshness=freshness, retest_count=retests, flip_status=flip_status,
                validity_status=validity, invalidation=round(invalidation, 2), target=None, rr_to_opposite_zone=None,
                decision_impact="NEUTRAL", scoring_breakdown=score_parts,
            )
            reaction = self.reaction_classifier.classify(temp_zone, candles_after, current_price)
            decision_impact = reaction.get("decision_impact") or ("SUPPORT_BULLISH" if zone_type == "DEMAND" and validity == "VALID" else "RESISTANCE_BEARISH" if zone_type == "SUPPLY" and validity == "VALID" else "BLOCK_UNTIL_RECLAIM")
            zones.append(SupplyDemandZone(
                zone_id=f"{symbol}-{timeframe}-{zone_type}-{i}-{str(prev[0].get('timestamp') or i)}",
                symbol=symbol,
                timeframe=timeframe,
                zone_type=zone_type,
                origin_time=str(prev[0].get("timestamp") or ""),
                source_time=str(c.get("timestamp") or ""),
                upper=round(base_high, 2),
                lower=round(base_low, 2),
                midpoint=round((base_high + base_low) / 2, 2),
                strength=round(strength, 2),
                freshness=freshness,
                retest_count=retests,
                flip_status=flip_status,
                validity_status=validity,
                invalidation=round(invalidation, 2),
                target=None,
                rr_to_opposite_zone=None,
                decision_impact=decision_impact,
                zone_state=str(reaction.get("zone_state") or validity),
                zone_reaction=str(reaction.get("zone_reaction") or "UNKNOWN"),
                scoring_breakdown=score_parts,
                evidence=[f"{timeframe} compact base + displacement", f"body/range={round(body/rng,2)}", f"retests={retests}", f"reaction={reaction.get('zone_reaction')}", f"score_parts={score_parts}"],
                no_lookahead_source_time=str(c.get("timestamp") or ""),
            ))
        # Collapse duplicate overlapping zones, keep strongest.
        zones.sort(key=lambda z: (z.strength, z.source_time), reverse=True)
        compact: list[SupplyDemandZone] = []
        for z in zones:
            if any(z.zone_type == x.zone_type and not (z.upper < x.lower or z.lower > x.upper) for x in compact):
                continue
            compact.append(z)
        return compact[:8]

    def _zone_retests(self, future: list[dict[str, Any]], zone_type: str, lower: float, upper: float) -> tuple[int, bool, bool]:
        retests = 0
        invalidated = False
        flipped = False
        for c in future:
            touches = c["low"] <= upper and c["high"] >= lower
            if touches:
                retests += 1
            if zone_type == "DEMAND" and c["close"] < lower:
                invalidated = True
            if zone_type == "SUPPLY" and c["close"] > upper:
                invalidated = True
            if invalidated and touches:
                flipped = True
        return retests, invalidated, flipped

    def _score_zone(self, candle: dict[str, Any], base: list[dict[str, Any]], atr: float, retests: int, invalidated: bool) -> float:
        rng = max(0.01, candle["high"] - candle["low"])
        body = abs(candle["close"] - candle["open"])
        body_score = min(30.0, body / rng * 30.0)
        displacement_score = min(28.0, rng / max(0.01, atr) * 14.0)
        vol = candle.get("volume", 0.0)
        base_vol = mean([x.get("volume", 0.0) for x in base] or [0.0])
        volume_score = 18.0 if vol and base_vol and vol >= base_vol * 1.2 else 8.0 if vol else 5.0
        freshness_score = max(0.0, 18.0 - retests * self.config.freshness_decay_per_retest)
        invalid_penalty = 45.0 if invalidated else 0.0
        return max(0.0, min(100.0, body_score + displacement_score + volume_score + freshness_score + 10.0 - invalid_penalty))

    def _price_location(self, price: float, demand: SupplyDemandZone | None, supply: SupplyDemandZone | None) -> str:
        if price <= 0:
            return "UNKNOWN"
        if demand and demand.lower <= price <= demand.upper:
            return "AT_DEMAND"
        if supply and supply.lower <= price <= supply.upper:
            return "AT_SUPPLY"
        if demand and supply:
            return "BETWEEN_DEMAND_SUPPLY"
        if demand:
            return "ABOVE_DEMAND"
        if supply:
            return "BELOW_SUPPLY"
        return "NO_NEAR_ZONE"

    def _insufficient(self, symbol: str, reason: str, source_time: str = "") -> ZoneIntelligenceResult:
        return ZoneIntelligenceResult(
            symbol=symbol or "UNKNOWN",
            status="INSUFFICIENT_DATA",
            data_quality="INSUFFICIENT",
            nearest_demand_zone=None,
            nearest_supply_zone=None,
            price_location="UNKNOWN",
            zone_state="INSUFFICIENT_DATA",
            zone_strength=0.0,
            zone_freshness="UNKNOWN",
            retest_count=0,
            zone_flip_status="UNKNOWN",
            zone_target=None,
            zone_invalidation=None,
            zone_rr=None,
            zone_decision_impact="WAIT_FOR_ZONE_DATA",
            zones=[],
            warnings=[reason],
            reasons=[reason],
            no_lookahead_source_time=source_time,
        )
