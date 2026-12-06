"""Seeded synthetic term-sheet generator (deterministic; used for samples, benchmarks, tests)."""
from __future__ import annotations

import random
from datetime import date, timedelta
from typing import Any, Dict, List

from .dates import DAY_COUNTS, add_months

_BDC = ("following", "modified_following", "preceding", "unadjusted")
_FREQ = (1, 2, 2, 2, 4, 12)


def generate(n: int, seed: int = 42) -> List[Dict[str, Any]]:
    rng = random.Random(seed)
    base = date(2024, 1, 2)
    out: List[Dict[str, Any]] = []
    for i in range(n):
        issue = base + timedelta(days=rng.randint(0, 2000))
        years_months = rng.randint(6, 12 * 30)
        maturity = add_months(issue, years_months, rng.random() < 0.2)
        coupon = round(rng.uniform(0.0, 0.12), 4)
        span = (maturity - issue).days
        settle = issue + timedelta(days=rng.randint(0, max(1, span - 1)))
        rec: Dict[str, Any] = {
            "id": f"B{i:06d}",
            "issue": issue.isoformat(),
            "maturity": maturity.isoformat(),
            "coupon": str(coupon),
            "frequency": rng.choice(_FREQ),
            "day_count": rng.choice(DAY_COUNTS),
            "bdc": rng.choice(_BDC),
            "eom": rng.random() < 0.3,
            "settlement": settle.isoformat(),
        }
        if rng.random() < 0.5:
            rec["quote_type"], rec["quote"] = "yield", str(round(rng.uniform(0.005, 0.15), 5))
        else:
            rec["quote_type"], rec["quote"] = "price", str(round(rng.uniform(60, 130), 4))
        if i % 25 == 0:
            p0 = rng.uniform(95, 105)
            eps = -rng.uniform(0.4, 3.0)
            rec["demand"] = {
                "observations": [[round(p0 * (1 + d), 4), round(1000 * (1 + d) ** eps, 4)] for d in (-0.02, -0.01, 0.0, 0.01, 0.02)],
                "target_quantity": 1000,
            }
        out.append(rec)
    return out
