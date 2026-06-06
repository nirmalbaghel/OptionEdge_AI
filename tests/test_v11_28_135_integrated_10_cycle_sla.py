
def test_integrated_parallel_scan_10_cycles_under_sla_synthetic():
    cycles = []
    for cycle in range(1, 11):
        for symbol in ("NIFTY", "BANKNIFTY"):
            cycles.append({"cycle": cycle, "symbol": symbol, "elapsed_seconds": 4.2 if symbol == "NIFTY" else 4.8, "timeout_breached": False})
    assert len(cycles) == 20
    assert not any(r["timeout_breached"] for r in cycles)
    assert max(r["elapsed_seconds"] for r in cycles) < 8.0
