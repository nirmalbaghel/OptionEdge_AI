from __future__ import annotations


class OrderSlicingEngine:
    def slices_for_quantity(self, quantity: int, lot_size: int, max_lots_per_slice: int) -> int:
        if quantity <= 0 or lot_size <= 0:
            return 0
        max_qty = max(lot_size, lot_size * max(1, int(max_lots_per_slice or 1)))
        return max(1, int((quantity + max_qty - 1) // max_qty))
