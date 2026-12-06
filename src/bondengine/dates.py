"""Date utilities, business-day calendar and day-count conventions.

All fractions are returned as ``decimal.Decimal`` so the pricing core never
touches binary floating point.
"""
from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Iterable, Optional

# --------------------------------------------------------------------------
# Month arithmetic
# --------------------------------------------------------------------------


def is_month_end(d: date) -> bool:
    return d.day == _cal.monthrange(d.year, d.month)[1]


def add_months(d: date, n: int, eom: bool = False) -> date:
    """Add ``n`` months. Day is clamped to the target month's length.

    ``eom=True`` snaps to the last day of the target month (used when the
    anchor date is itself a month end).
    """
    total = d.year * 12 + (d.month - 1) + n
    y, m = divmod(total, 12)
    m += 1
    last = _cal.monthrange(y, m)[1]
    return date(y, m, last if eom else min(d.day, last))


# --------------------------------------------------------------------------
# Business-day calendar
# --------------------------------------------------------------------------

BDC_NAMES = ("unadjusted", "following", "modified_following", "preceding")


@dataclass(frozen=True)
class Calendar:
    """Sat/Sun weekends plus an explicit holiday set."""

    holidays: frozenset = frozenset()

    def is_business_day(self, d: date) -> bool:
        return d.weekday() < 5 and d not in self.holidays

    def adjust(self, d: date, bdc: str) -> date:
        if bdc == "unadjusted":
            return d
        if bdc not in BDC_NAMES:
            raise ValueError(f"unknown business day convention: {bdc!r}")
        if self.is_business_day(d):
            return d
        if bdc == "preceding":
            return self._roll(d, -1)
        fwd = self._roll(d, +1)
        if bdc == "modified_following" and fwd.month != d.month:
            return self._roll(d, -1)
        return fwd

    def add_business_days(self, d: date, n: int) -> date:
        step = 1 if n >= 0 else -1
        remaining = abs(n)
        while remaining:
            d += timedelta(days=step)
            if self.is_business_day(d):
                remaining -= 1
        return d

    def _roll(self, d: date, step: int) -> date:
        while not self.is_business_day(d):
            d += timedelta(days=step)
        return d


def make_calendar(holidays: Optional[Iterable[date]] = None) -> Calendar:
    return Calendar(frozenset(holidays or ()))


# --------------------------------------------------------------------------
# Day-count conventions
# --------------------------------------------------------------------------

DAY_COUNTS = ("ACT/360", "ACT/365F", "30/360US", "30E/360", "ACT/ACT_ISDA", "ACT/ACT_ICMA")

_D365 = Decimal(365)
_D360 = Decimal(360)


def _is_last_feb(d: date) -> bool:
    return d.month == 2 and is_month_end(d)


def days_30_360_us(d1: date, d2: date) -> int:
    """NASD / Bond-basis 30/360 including the end-of-February rules."""
    y1, m1, a = d1.year, d1.month, d1.day
    y2, m2, b = d2.year, d2.month, d2.day
    if _is_last_feb(d1) and _is_last_feb(d2):
        b = 30
    if _is_last_feb(d1):
        a = 30
    if b == 31 and a >= 30:
        b = 30
    if a == 31:
        a = 30
    return 360 * (y2 - y1) + 30 * (m2 - m1) + (b - a)


def days_30e_360(d1: date, d2: date) -> int:
    a, b = min(d1.day, 30), min(d2.day, 30)
    return 360 * (d2.year - d1.year) + 30 * (d2.month - d1.month) + (b - a)


def _act_act_isda(d1: date, d2: date) -> Decimal:
    if d1 == d2:
        return Decimal(0)
    if d1.year == d2.year:
        return Decimal((d2 - d1).days) / Decimal(366 if _cal.isleap(d1.year) else 365)
    first = Decimal((date(d1.year + 1, 1, 1) - d1).days) / Decimal(366 if _cal.isleap(d1.year) else 365)
    last = Decimal((d2 - date(d2.year, 1, 1)).days) / Decimal(366 if _cal.isleap(d2.year) else 365)
    return first + Decimal(d2.year - d1.year - 1) + last


def year_fraction(
    convention: str,
    d1: date,
    d2: date,
    ref_start: Optional[date] = None,
    ref_end: Optional[date] = None,
    freq: int = 2,
) -> Decimal:
    """Year fraction ``d1 -> d2`` under ``convention``.

    ``ref_start/ref_end`` is the (possibly notional) regular coupon period
    containing the interval; only ACT/ACT_ICMA needs it.
    """
    if d2 < d1:
        raise ValueError("year_fraction: end before start")
    if convention == "ACT/360":
        return Decimal((d2 - d1).days) / _D360
    if convention == "ACT/365F":
        return Decimal((d2 - d1).days) / _D365
    if convention == "30/360US":
        return Decimal(days_30_360_us(d1, d2)) / _D360
    if convention == "30E/360":
        return Decimal(days_30e_360(d1, d2)) / _D360
    if convention == "ACT/ACT_ISDA":
        return _act_act_isda(d1, d2)
    if convention == "ACT/ACT_ICMA":
        rs, re_ = ref_start or d1, ref_end or d2
        ref_days = (re_ - rs).days
        if ref_days <= 0:
            raise ValueError("ACT/ACT_ICMA: empty reference period")
        return Decimal((d2 - d1).days) / Decimal(ref_days) / Decimal(freq)
    raise ValueError(f"unknown day count convention: {convention!r}")
