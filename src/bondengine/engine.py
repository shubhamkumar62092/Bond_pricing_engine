"""Batch engine: record -> result, ordered and deterministic.

Each record is priced independently; failures are isolated to that record's
``error`` field so a bad term sheet can never poison a batch. ``Pool.map``
preserves input order, so output is byte-identical for any worker count.
"""
from __future__ import annotations

import hashlib
import json
from datetime import date
from decimal import Decimal
from multiprocessing import Pool
from typing import Any, Dict, List, Mapping, Sequence

from .bond import Bond
from .demand import fit_demand
from .pricing import analytics_from_price, analytics_from_yield, quantize

SHARED_FIELDS = ("clean", "dirty", "accrued", "ytm", "macaulay", "modified", "dv01", "convexity")
_PLACES = {"clean": 10, "dirty": 10, "accrued": 10, "ytm": 12, "macaulay": 8, "modified": 8, "dv01": 10, "convexity": 8}


def _fmt(x: Decimal, places: int) -> str:
    """Fixed-point string, never scientific ('0E-10' for zero would break downstream parsers)."""
    return format(quantize(x, places), "f")


def price_record(rec: Mapping[str, Any]) -> Dict[str, Any]:
    rid = str(rec.get("id", "?"))
    try:
        bond = Bond.from_dict(rec)
        settle = date.fromisoformat(rec["settlement"])
        qt = rec.get("quote_type", "yield")
        q = rec["quote"]
        q = q if isinstance(q, Decimal) else Decimal(str(q))
        if qt == "yield":
            a = analytics_from_yield(bond, settle, q)
        elif qt == "price":
            a = analytics_from_price(bond, settle, q)
        else:
            raise ValueError(f"quote_type must be 'yield' or 'price', got {qt!r}")
        out: Dict[str, Any] = {"id": rid}
        for name in SHARED_FIELDS:
            out[name] = _fmt(getattr(a, name), _PLACES[name])
        dm = rec.get("demand")
        if dm:
            curve = fit_demand([(Decimal(str(p)), Decimal(str(qq))) for p, qq in dm["observations"]])
            out["elasticity"] = _fmt(curve.elasticity, 8)
            out["demand_regime"] = curve.revenue_regime()
            if "target_quantity" in dm:
                out["demand_clearing_price"] = _fmt(curve.clearing_price(Decimal(str(dm["target_quantity"]))), 8)
        return out
    except Exception as exc:  # isolate per-record failure
        return {"id": rid, "error": f"{type(exc).__name__}: {exc}"}


def load_records(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as fh:
        data = json.load(fh, parse_float=Decimal)
    return data["bonds"] if isinstance(data, dict) else data


def price_batch(records: Sequence[Mapping[str, Any]], workers: int = 1, chunksize: int = 256) -> List[Dict[str, Any]]:
    if workers <= 1 or len(records) < 2 * chunksize:
        return [price_record(r) for r in records]
    with Pool(workers) as pool:
        return pool.map(price_record, records, chunksize=chunksize)


def digest(results: Sequence[Mapping[str, Any]]) -> str:
    blob = json.dumps(list(results), sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(blob).hexdigest()
