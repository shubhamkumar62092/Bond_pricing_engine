"""Benchmarks: per-call latency percentiles and batch throughput."""
from __future__ import annotations

import os
import platform
import sys
import time
from datetime import date
from decimal import Decimal
from typing import Any, Dict, List

from .bond import Bond, build_schedule
from .datagen import generate
from .engine import price_batch, price_record
from .pricing import analytics_from_yield, yield_from_price, price_from_yield


def _pct(sorted_ns: List[int], p: float) -> float:
    return sorted_ns[min(len(sorted_ns) - 1, int(p / 100 * len(sorted_ns)))] / 1000.0  # microseconds


def run_bench(n: int = 5000, workers: int = 2, seed: int = 7) -> Dict[str, Any]:
    recs = generate(n, seed)
    for r in recs:
        r.pop("demand", None)
    bonds = []
    for r in recs:
        b = Bond.from_dict(r)
        bonds.append((b, date.fromisoformat(r["settlement"]), Decimal(str(r["quote"])), r["quote_type"]))

    # cold: schedule construction cost (cache cleared); warm numbers below assume cached schedules
    build_schedule.cache_clear()
    cold = []
    for b, *_ in bonds:
        t0 = time.perf_counter_ns()
        build_schedule(b)
        cold.append(time.perf_counter_ns() - t0)
    cold.sort()

    def lat(fn) -> Dict[str, float]:
        ts = []
        for item in bonds:
            t0 = time.perf_counter_ns()
            fn(item)
            ts.append(time.perf_counter_ns() - t0)
        ts.sort()
        return {"p50_us": _pct(ts, 50), "p95_us": _pct(ts, 95), "p99_us": _pct(ts, 99)}

    res: Dict[str, Any] = {
        "env": {"python": sys.version.split()[0], "platform": platform.platform(), "cpus": os.cpu_count(), "n": n, "seed": seed},
        "schedule_build_cold": {"p50_us": _pct(cold, 50), "p95_us": _pct(cold, 95), "p99_us": _pct(cold, 99)},
        "price_from_yield": lat(lambda it: price_from_yield(it[0], it[1], it[2] if it[3] == "yield" else Decimal("0.05"))),
        "full_analytics_from_yield": lat(lambda it: analytics_from_yield(it[0], it[1], it[2] if it[3] == "yield" else Decimal("0.05"))),
    }
    # yield solve: use price implied by 5% so the solve always has a valid root
    solve_items = []
    for b, s, _q, _t in bonds:
        solve_items.append((b, s, price_from_yield(b, s, Decimal("0.05"))[0]))
    ts = []
    for b, s, p in solve_items:
        t0 = time.perf_counter_ns()
        yield_from_price(b, s, p)
        ts.append(time.perf_counter_ns() - t0)
    ts.sort()
    res["yield_from_price"] = {"p50_us": _pct(ts, 50), "p95_us": _pct(ts, 95), "p99_us": _pct(ts, 99)}

    for w in sorted({1, workers}):
        t0 = time.perf_counter()
        out = price_batch(recs, workers=w, chunksize=128)
        dt = time.perf_counter() - t0
        res[f"batch_workers_{w}"] = {"seconds": round(dt, 3), "bonds_per_sec": round(n / dt), "errors": sum(1 for o in out if "error" in o)}
    return res
