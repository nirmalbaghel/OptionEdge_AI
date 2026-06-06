from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, List, Tuple
from optionedge_ai.contracts.models import OptionChainSnapshot
from optionedge_ai.option_chain.option_chain_intelligence import OptionChainIntelligence


class OptionChainAnalyzer:
    """Institutional option-chain analyzer.

    Phase-6 hardened chain engine: full-chain normalization, OI velocity,
    anomaly detection, depth imbalance, strike ranking, skew, support/resistance
    confidence, writing/unwinding classification, dealer gamma proxy, expected
    move boundaries and compression/expansion state.
    """

    def __init__(self) -> None:
        self.intelligence = OptionChainIntelligence()

    def build_snapshot(self, instrument: str, expiry: str, spot: float, rows: List[Dict[str, Any]]) -> OptionChainSnapshot:
        clean = [self._normalize_row(r) for r in rows if r.get("strike") is not None]
        clean.sort(key=lambda r: float(r["strike"]))
        ce_oi = sum(float(r.get("ce_oi") or 0) for r in clean)
        pe_oi = sum(float(r.get("pe_oi") or 0) for r in clean)
        pcr = pe_oi / ce_oi if ce_oi > 0 else None
        max_pain = self._estimate_max_pain(clean)
        atm = min((float(r["strike"]) for r in clean), key=lambda x: abs(x - spot), default=round(spot / 100) * 100)
        ce_wall, pe_wall = self._oi_walls(clean)
        liquidity = self._liquidity_score(clean)
        spread_score = self._spread_score(clean)
        oi_score = self._oi_score(pcr, clean, atm)
        stale_rows = sum(1 for r in clean if r.get("stale") or r.get("quality", 100) < 40)
        chain_intel = self.intelligence.analyze(clean, spot, atm, {expiry: clean})
        metadata = {
            "row_count": len(clean),
            "ce_oi_total": round(ce_oi, 2),
            "pe_oi_total": round(pe_oi, 2),
            "atm_distance": round(abs(atm - spot), 2) if atm else None,
            "chain_intelligence": chain_intel,
            "oi_velocity_score": chain_intel.oi_velocity_score,
            "volume_oi_anomaly_score": chain_intel.volume_oi_anomaly_score,
            "depth_imbalance_score": chain_intel.depth_imbalance_score,
            "liquidity_rank_quality": chain_intel.liquidity_rank_quality,
            "call_put_skew_score": chain_intel.call_put_skew_score,
            "support_resistance_confidence": chain_intel.support_resistance_confidence,
            "writing_unwinding_score": chain_intel.writing_unwinding_score,
            "dealer_gamma_exposure": chain_intel.dealer_gamma_exposure,
            "expected_move_low": chain_intel.expected_move_low,
            "expected_move_high": chain_intel.expected_move_high,
            "compression_expansion_state": chain_intel.compression_expansion_state,
        }
        return OptionChainSnapshot(datetime.now(), instrument, expiry, spot, clean, pcr, max_pain, liquidity, spread_score, oi_score, atm, ce_wall, pe_wall, stale_rows, metadata)

    def _normalize_row(self, r: Dict[str, Any]) -> Dict[str, Any]:
        out = dict(r)
        for side in ("ce", "pe"):
            bid = float(out.get(f"{side}_bid") or 0)
            ask = float(out.get(f"{side}_ask") or 0)
            ltp = float(out.get(f"{side}_ltp") or 0)
            mid = (bid + ask) / 2 if bid > 0 and ask > 0 else ltp
            spread_pct = ((ask - bid) / mid * 100) if mid > 0 and ask >= bid > 0 else None
            out[f"{side}_mid"] = round(mid, 2) if mid else None
            out[f"{side}_spread_pct"] = round(spread_pct, 4) if spread_pct is not None else None
            vol = float(out.get(f"{side}_volume") or 0)
            oi = float(out.get(f"{side}_oi") or 0)
            q = 100.0
            if mid <= 0:
                q -= 35
            if spread_pct is None:
                q -= 20
            elif spread_pct > 2.0:
                q -= min(40, spread_pct * 6)
            if vol <= 0:
                q -= 20
            if oi <= 0:
                q -= 15
            out[f"{side}_quality"] = max(0.0, min(100.0, round(q, 2)))
        spreads = [float(out.get("ce_spread_pct") or 0), float(out.get("pe_spread_pct") or 0)]
        spreads = [x for x in spreads if x > 0]
        out["avg_spread_pct"] = round(sum(spreads) / len(spreads), 4) if spreads else None
        out["quality"] = round((float(out.get("ce_quality") or 0) + float(out.get("pe_quality") or 0)) / 2, 2)
        return out

    def _estimate_max_pain(self, rows: List[Dict[str, Any]]) -> float | None:
        if not rows:
            return None
        strikes = [float(r["strike"]) for r in rows]
        best, best_pain = None, float("inf")
        for s in strikes:
            pain = 0.0
            for r in rows:
                k = float(r.get("strike") or 0)
                pain += max(0, s - k) * float(r.get("ce_oi") or 0)
                pain += max(0, k - s) * float(r.get("pe_oi") or 0)
            if pain < best_pain:
                best, best_pain = s, pain
        return best

    def _oi_walls(self, rows: List[Dict[str, Any]]) -> Tuple[float | None, float | None]:
        ce = max(rows, key=lambda r: float(r.get("ce_oi") or 0), default=None)
        pe = max(rows, key=lambda r: float(r.get("pe_oi") or 0), default=None)
        return (float(ce["strike"]) if ce else None, float(pe["strike"]) if pe else None)

    def _liquidity_score(self, rows: List[Dict[str, Any]]) -> float:
        if not rows:
            return 0.0
        volumes = [float(r.get("ce_volume") or 0) + float(r.get("pe_volume") or 0) for r in rows]
        qualities = [float(r.get("quality") or 0) for r in rows]
        volume_component = min(100.0, sum(volumes) / 5000.0)
        quality_component = sum(qualities) / len(qualities)
        return round(max(0.0, min(100.0, 0.45 * volume_component + 0.55 * quality_component)), 2)

    def _spread_score(self, rows: List[Dict[str, Any]]) -> float:
        spreads = []
        for r in rows:
            for side in ("ce", "pe"):
                sp = r.get(f"{side}_spread_pct")
                if sp is not None:
                    spreads.append(float(sp))
        if not spreads:
            return 0.0
        avg = sum(spreads) / len(spreads)
        return round(max(0.0, min(100.0, 100 - avg * 25)), 2)

    def _oi_score(self, pcr: float | None, rows: List[Dict[str, Any]], atm: float) -> float:
        if pcr is None:
            return 35.0
        balance = max(0, min(100, 100 - abs(pcr - 1.0) * 75))
        near_oi = 0.0
        total_oi = 0.0
        for r in rows:
            oi = float(r.get("ce_oi") or 0) + float(r.get("pe_oi") or 0)
            total_oi += oi
            if abs(float(r.get("strike") or 0) - atm) <= 250:
                near_oi += oi
        concentration = (near_oi / total_oi * 100) if total_oi else 30.0
        return round(max(0.0, min(100.0, 0.65 * balance + 0.35 * concentration)), 2)
