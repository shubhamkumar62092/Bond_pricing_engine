"""CLI:  python -m bondengine {demo,price,bench,gen}"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from .bench import run_bench
from .datagen import generate
from .engine import digest, load_records, price_batch


def _write(path: str, obj) -> None:
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1, sort_keys=True)
        fh.write("\n")


def cmd_price(a) -> int:
    recs = load_records(a.input)
    t0 = time.perf_counter()
    out = price_batch(recs, workers=a.workers)
    dt = time.perf_counter() - t0
    _write(a.output, out)
    errs = sum(1 for o in out if "error" in o)
    print(f"priced {len(out)} records ({errs} rejected) in {dt:.2f}s with {a.workers} worker(s)")
    print(f"output: {a.output}\nsha256: {digest(out)}")
    return 0


def cmd_demo(a) -> int:
    print("== Yubi Bond Pricing Engine: end-to-end demo ==")
    ns = argparse.Namespace(input=a.input, output=a.output, workers=a.workers)
    cmd_price(ns)
    print("\n== Benchmark (n=5000, seeded synthetic term sheets) ==")
    print(json.dumps(run_bench(5000, a.workers), indent=1))
    return 0


def cmd_bench(a) -> int:
    print(json.dumps(run_bench(a.n, a.workers), indent=1))
    return 0


def cmd_gen(a) -> int:
    _write(a.output, {"bonds": generate(a.n, a.seed)})
    print(f"wrote {a.n} term sheets to {a.output}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="bondengine")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name, fn in (("price", cmd_price), ("demo", cmd_demo)):
        p = sub.add_parser(name)
        p.add_argument("--input", default="data/sample_bonds.json")
        p.add_argument("--output", default="out/results.json")
        p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
        p.set_defaults(fn=fn)
    p = sub.add_parser("bench")
    p.add_argument("--n", type=int, default=5000)
    p.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    p.set_defaults(fn=cmd_bench)
    p = sub.add_parser("gen")
    p.add_argument("--n", type=int, default=2000)
    p.add_argument("--seed", type=int, default=42)
    p.add_argument("--output", default="data/sample_bonds.json")
    p.set_defaults(fn=cmd_gen)
    a = ap.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    sys.exit(main())
