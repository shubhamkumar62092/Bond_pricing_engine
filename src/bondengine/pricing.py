"""Deterministic yield <-> price engine (street convention) in Decimal.

Dirty price per 100 face, with ``w`` the fraction of the current coupon period
remaining and ``v = 1/(1+y/f)``::

    P = sum_k CF_k * v^(w+k)                       (k = 0 .. N-1, N > 1)
    P = (R + c) / (1 + w*y/f)                      (N == 1, simple yield)
    clean = P - accrued,  accrued = c_cur * (1 - w)

``w = 1 - yf(start, settle) / yf(start, end)`` under the bond's day count, which
reproduces the Excel/Bloomberg PRICE definition for 30/360 and ACT bases.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import List, Tuple

from .bond import Bond, Period, build_schedule
from .dates import year_fraction

CTX = Context(prec=34, rounding=ROUND_HALF_EVEN)
_ONE = Decimal(1)
_ZERO = Decimal(0)
_TOL = Decimal("1e-22")
_Y_LO = Decimal("-0.99")     # in units of f: keeps 1 + y/f > 0
_Y_HI = Decimal("50")


@dataclass(frozen=True)
class Analytics:
    clean: Decimal
    dirty: Decimal
    accrued: Decimal
    ytm: Decimal
    macaulay: Decimal
    modified: Decimal
    dv01: Decimal          # price change per 1bp, per 100 face
    convexity: Decimal


def _locate(bond: Bond, settle: date) -> Tuple[int, List[Period]]:
    sched = build_schedule(bond)
    if settle < sched.periods[0].start:
        raise ValueError("settlement before issue date")
    idx = bisect_right(sched.ends, settle)
    if idx >= len(sched.periods):
        raise ValueError("settlement on or after maturity")
    return idx, sched.periods


def _state(bond: Bond, settle: date):
    """Return (flows, w, accrued, cur_period) for cash flows after ``settle``."""
    idx, periods = _locate(bond, settle)
    cur = periods[idx]
    ref_end = cur.end
    denom = year_fraction(bond.day_count, cur.start, cur.end, cur.ref_start, ref_end, bond.frequency)
    num = year_fraction(bond.day_count, cur.start, settle, cur.ref_start, ref_end, bond.frequency)
    frac = num / denom
    w = _ONE - frac
    accrued = cur.coupon * frac
    flows = [p.coupon for p in periods[idx:]]
    flows[-1] = flows[-1] + bond.redemption
    return flows, w, accrued


def _pv(flows: List[Decimal], w: Decimal, y: Decimal, f: int, derivs: bool = True):
    """Dirty price and first/second derivative wrt y. Caller holds CTX."""
    fd = Decimal(f)
    if len(flows) == 1:
        d = _ONE + w * y / fd
        p = flows[0] / d
        if not derivs:
            return p, _ZERO, _ZERO
        k = flows[0] * (w / fd)
        return p, -k / (d * d), 2 * k * (w / fd) / (d * d * d)
    v = _ONE / (_ONE + y / fd)
    cur = v ** w
    p = dp = d2p = _ZERO
    n = w
    for cf in flows:
        term = cf * cur
        p += term
        if derivs:
            dp -= term * n
            d2p += term * n * (n + _ONE)
        cur *= v
        n += _ONE
    if derivs:
        dp = dp * v / fd
        d2p = d2p * v * v / (fd * fd)
    return p, dp, d2p


def _check(bond: Bond, settle: date):
    if not isinstance(settle, date):
        raise TypeError("settle must be a date")


def accrued_interest(bond: Bond, settle: date) -> Decimal:
    with _ctx():
        return _state(bond, settle)[2]


def _ctx():
    return localcontext(CTX)


def price_from_yield(bond: Bond, settle: date, ytm: Decimal) -> Tuple[Decimal, Decimal, Decimal]:
    """Return (clean, dirty, accrued) per 100 face."""
    _check(bond, settle)
    with _ctx():
        flows, w, acc = _state(bond, settle)
        f = Decimal(bond.frequency)
        if ytm / f <= -_ONE:
            raise ValueError("yield too negative (1 + y/f <= 0)")
        dirty = _pv(flows, w, ytm, bond.frequency, derivs=False)[0]
        return dirty - acc, dirty, acc


def yield_from_price(bond: Bond, settle: date, clean: Decimal) -> Decimal:
    """Safeguarded Newton: bracketed bisection fallback, price monotone in y."""
    _check(bond, settle)
    if clean <= 0:
        raise ValueError("price must be positive")
    with _ctx():
        flows, w, acc = _state(bond, settle)
        f = bond.frequency
        fd = Decimal(f)
        target = clean + acc
        lo, hi = _Y_LO * fd, _Y_HI
        p_lo = _pv(flows, w, lo, f, derivs=False)[0]
        p_hi = _pv(flows, w, hi, f, derivs=False)[0]
        if not (p_hi <= target <= p_lo):
            raise ValueError("price outside solvable yield range")
        y = max(lo + _TOL, min(hi - _TOL, bond.coupon if bond.coupon > 0 else Decimal("0.05")))
        for _ in range(200):
            p, dp, _d2 = _pv(flows, w, y, f)
            err = p - target
            if err > 0:
                lo = y
            else:
                hi = y
            if abs(err) < _TOL:
                return y
            y_new = y - err / dp if dp != 0 else (lo + hi) / 2
            if not (lo < y_new < hi):
                y_new = (lo + hi) / 2
            if abs(y_new - y) < _TOL:
                return y_new
            y = y_new
        raise ArithmeticError("yield solver did not converge")


def analytics_from_yield(bond: Bond, settle: date, ytm: Decimal) -> Analytics:
    _check(bond, settle)
    with _ctx():
        flows, w, acc = _state(bond, settle)
        f = bond.frequency
        fd = Decimal(f)
        if ytm / fd <= -_ONE:
            raise ValueError("yield too negative (1 + y/f <= 0)")
        p, dp, d2p = _pv(flows, w, ytm, f)
        modified = -dp / p
        if len(flows) == 1:
            macaulay = w / fd          # single remaining flow: time to payment
        else:
            macaulay = modified * (_ONE + ytm / fd)
        return Analytics(
            clean=p - acc,
            dirty=p,
            accrued=acc,
            ytm=ytm,
            macaulay=macaulay,
            modified=modified,
            dv01=-dp * Decimal("0.0001"),
            convexity=d2p / p,
        )


def analytics_from_price(bond: Bond, settle: date, clean: Decimal) -> Analytics:
    return analytics_from_yield(bond, settle, yield_from_price(bond, settle, clean))


def quantize(x: Decimal, places: int) -> Decimal:
    return x.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_EVEN)
