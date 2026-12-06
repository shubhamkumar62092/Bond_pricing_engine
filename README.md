# Yubi Challenge – Problem 1: High-Precision Bond Pricing Engine

Deterministic, high-throughput bond pricing in pure-stdlib Python (`decimal`, 34-digit precision, zero runtime dependencies).

## Run (one command)
```bash
make run                # ~7 s: prices data/sample_bonds.json, prints sha256 + latency/throughput benchmark
# or, containerised (also runs the test suite at build time):
docker build -t yubi-bond . && docker run --rm yubi-bond
make test               # 56 unit / invariant / edge-case tests
```
Requires Python >= 3.11 (tested on 3.13). `pip install -r requirements.txt` is only needed for `make test`.

## Architecture
```
 term sheet (JSON, floats parsed as Decimal)
        |
   bond.py ──> Bond (frozen, hashable) ──> build_schedule() [lru_cache]
        |            backward-from-maturity, EOM, short first stub, business-day adjustment
   dates.py   6 day counts (ACT/360, ACT/365F, 30/360US, 30E/360, ACT/ACT ISDA, ACT/ACT ICMA) + calendar
        |
   pricing.py  yield <-> price, accrued, Macaulay/modified duration, DV01, convexity (analytic derivatives)
   curve.py    zero-curve PV (log-linear DF) + z-spread
   demand.py   constant-elasticity demand fit (log-log OLS) + demand-clearing price
        |
   engine.py   ordered batch (multiprocessing.Pool.map), per-record error isolation, sha256 digest
```
CLI: `python -m bondengine {demo,price,bench,gen}`; input format: see `data/sample_bonds.json`.

## Layout
`src/bondengine/` code · `tests/` pytest suite · `data/` seeded sample · `SUBMISSION.md` write-up.
