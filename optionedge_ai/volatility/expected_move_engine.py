from __future__ import annotations
import math

class ExpectedMoveEngine:
    def evaluate(self, spot: float, implied_vol: float, dte_days: float) -> dict:
        spot = float(spot or 0.0); iv = float(implied_vol or 0.0); dte = max(float(dte_days or 0.0), 0.05)
        move = spot * iv * math.sqrt(dte / 365.0) if spot > 0 and iv > 0 else 0.0
        return {"expected_move_points": round(move, 2), "expected_move_pct": round((move/spot*100.0) if spot else 0.0, 4), "expected_move_low": round(spot-move, 2), "expected_move_high": round(spot+move, 2), "dte_days": round(dte, 4)}
