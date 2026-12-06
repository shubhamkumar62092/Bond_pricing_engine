# Problem 1 – High-Precision Bond Pricing Engine

**Candidate Name:** Shubham Kumar
**Institution & Roll Identifier:** VIT Bhopal University | 23BAI10600
**GitHub Repository Link:**(https://github.com/shubhamkumar62092/Bond_pricing_engine)>
**Target Commit Hash:** git@github.com:shubhamkumar62092/Bond_pricing_engine.git

## 1. Problem Definition
Price fixed-coupon bonds deterministically and at high throughput from market quotes (yield or price) and complex term sheets: day-count fractions, cash-flow schedules, business-day rules, accrued interest and risk, plus the price elasticity of demand for an issue.

## 2. Solution Approach with use case
1. A desk submits term sheets (JSON) with a yield *or* clean-price quote and settlement date.
2. The engine builds (and caches) the coupon schedule, then returns clean/dirty/accrued, YTM, Macaulay/modified duration, DV01, convexity.
3. Optional `demand` block (price/quantity observations) returns elasticity and the price clearing a target allotment.
4. Bad records return an `error` field; the rest of the batch is unaffected.

Trade-offs: `Decimal` (34 digits) over float, chosen for exact reproducibility and controlled rounding, at the cost of speed (~40 µs/price; I did not benchmark a float version). Stdlib only, so builds cannot break on dependencies.

## 3. User Interface
CLI + JSON in/out (`python -m bondengine price`). No GUI: output is machine-consumed.

## 4. System Architecture & Technical Approach
Street-convention dirty price with `w = 1 − yf(start,settle)/yf(start,end)` (fraction of the period left):
`P = Σ CF_k · v^(w+k)`, `v = 1/(1+y/f)`; single remaining flow uses simple yield `(R+c)/(1+w·y/f)`. `clean = P − accrued`.
Coupons are `100·rate·yf(period)`, so every day count is handled uniformly (ICMA uses a notional reference period for stubs).
Yield solve: Newton with analytic dP/dy inside a maintained bisection bracket (price is strictly monotone in y), so convergence is guaranteed. Risk uses closed-form derivatives from the same loop; one fractional power per bond, then repeated multiplication.
Schedules are frozen dataclasses cached with `lru_cache`. Curve PV uses log-linear discount factors; demand uses log-log OLS (exact for constant elasticity).

## 5. Invariants, Concurrency & Edge Conditions
Invariants (all tested): price = 100 at par on a coupon date when y = coupon; price strictly decreasing in y; clean + accrued = dirty; 0 ≤ accrued ≤ period coupon; yield→price→yield error < 1e-15 on 400 random bonds; DV01/convexity match central finite differences; ordered output is byte-identical for 1 or N workers and any chunk size; clearing price monotone in quantity.
Oracles: Excel `PRICE`/`YIELD` documented examples (94.63436162; 6.5%) and an independent float implementation.
Edges: settlement on coupon/last-period/day-before-maturity, short first stub, EOM and leap-year February, weekend/holiday payments under all four conventions, zero coupon, negative yields, redemption premium, invalid settlement, unsolvable prices, upward-sloping or degenerate demand data. 56 tests.

## 6. Empirical Benchmarks
Environment: 2 vCPU Linux sandbox, CPython 3.13, 5,000 seeded synthetic bonds (`seed=7`, mixed day counts/frequencies/maturities up to 30y). Warm schedule cache.

| Operation | p50 | p95 | p99 |
|---|---|---|---|
| price from yield | 40 µs | 78 µs | 115 µs |
| full analytics from yield | 52 µs | 140 µs | 236 µs |
| yield from price (solve) | 360 µs | 960 µs | 1.7 ms |
| schedule build (cold) | 88 µs | 595 µs | 840 µs |

Batch (quote→full analytics, includes yield solves): 3.3k bonds/s on 1 worker, 5.8k/s on 2 workers (~1.8×). 13 of 5,000 synthetic quotes are rejected because no yield can justify them (price above total remaining payoff). Numbers are from my sandbox and vary by machine.

## 7. Trade-Offs & Scalability Limits
Decimal trades speed for reproducibility. At 10× volume the bottlenecks are the Decimal yield solver (≈360 µs) and per-process schedule caches. Remedy: float64/NumPy vectorised fast path with Decimal re-verification of outputs, warm-starting Newton from the previous yield of the same bond, sharding by bond-id hash so caches stay local, and a Rust core behind the same interface. Not covered: long first stubs, ex-dividend periods, callable/floating bonds, curve bootstrapping.

## 8. AI Assistance Audit Log
Tool: Claude (Sonnet 5.5) generated the initial code and tests; I reviewed and run everything.
Flaws found in AI output, diagnosed and fixed:
1. **Output formatting bug:** zero values serialised as `0E-10` (`str(Decimal)` uses scientific notation after `quantize`). Caught by a par-bond test; fixed with fixed-point `format(x, "f")` and a test forbidding exponents.
2. **Misleading benchmark:** `price_from_yield` appeared slower than full analytics because warm-up covered only 200 bonds, so cold schedule builds polluted it. Fixed by measuring cold schedule cost separately and warming the cache.
3. **Wrong test oracle:** flat-curve test hard-coded the redemption at period 19 for a 10-period bond; also `clean+accrued==dirty` was checked in the default 28-digit context while the engine uses 34. Test logic fixed, not the engine.
