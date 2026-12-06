"""Zero-curve pricing and z-spread (continuous compounding, log-linear DF)."""
from __future__ import annotations

from bisect import bisect_left
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Sequence, Tuple

from .bond import Bond, build_schedule
from .dates import year_fraction
from .pricing import CTX, _locate, _state, _ctx

from decimal import localcontext


@dataclass(frozen=True)
class ZeroCurve:
    """Continuously-compounded zero rates at ``tenors`` (years, ascending).

    Interpolation is linear in ``r(t)*t`` (i.e. log-linear discount factors),
    flat zero rate outside the node range. Arbitrage-free for any positive
    forward rates implied by the inputs.
    """

    tenors: Tuple[Decimal, ...]
    rates: Tuple[Decimal, ...]

    def __post_init__(self) -> None:
        if len(self.tenors) != len(self.rates) or not self.tenors:
            raise ValueError("curve needs matching non-empty tenors/rates")
        if any(b <= a for a, b in zip(self.tenors, self.tenors[1:])) or self.tenors[0] <= 0:
            raise ValueError("tenors must be positive and strictly increasing")

    def zero(self, t: Decimal) -> Decimal:
        ts, rs = self.tenors, self.rates
        if t <= ts[0]:
            return rs[0]
        if t >= ts[-1]:
            return rs[-1]
        i = bisect_left(ts, t)
        t0, t1 = ts[i - 1], ts[i]
        x0, x1 = rs[i - 1] * t0, rs[i] * t1
        return (x0 + (x1 - x0) * (t - t0) / (t1 - t0)) / t

    def discount(self, t: Decimal, spread: Decimal = Decimal(0)) -> Decimal:
        with localcontext(CTX):
            return (-(self.zero(t) + spread) * t).exp()


def _flows_with_times(bond: Bond, valuation: date):
    idx, periods = _locate(bond, valuation)
    flows, _w, acc = _state(bond, valuation)
    times = [year_fraction("ACT/365F", valuation, max(p.pay, valuation)) for p in periods[idx:]]
    return flows, times, acc


def price_from_curve(bond: Bond, valuation: date, curve: ZeroCurve, spread: Decimal = Decimal(0)) -> Tuple[Decimal, Decimal, Decimal]:
    """Return (clean, dirty, accrued) per 100 face."""
    with _ctx():
        flows, times, acc = _flows_with_times(bond, valuation)
        dirty = sum((cf * curve.discount(t, spread) for cf, t in zip(flows, times)), Decimal(0))
        return dirty - acc, dirty, acc


def z_spread(bond: Bond, valuation: date, curve: ZeroCurve, clean: Decimal) -> Decimal:
    """Spread s so that curve+s reprices ``clean`` (bisection; price decreasing in s)."""
    if clean <= 0:
        raise ValueError("price must be positive")
    with _ctx():
        flows, times, acc = _flows_with_times(bond, valuation)
        target = clean + acc

        def pv(s: Decimal) -> Decimal:
            return sum((cf * curve.discount(t, s) for cf, t in zip(flows, times)), Decimal(0))

        lo, hi = Decimal("-0.5"), Decimal("5")
        if not (pv(hi) <= target <= pv(lo)):
            raise ValueError("price outside solvable spread range")
        for _ in range(120):
            mid = (lo + hi) / 2
            if pv(mid) > target:
                lo = mid
            else:
                hi = mid
            if hi - lo < Decimal("1e-24"):
                break
        return (lo + hi) / 2
