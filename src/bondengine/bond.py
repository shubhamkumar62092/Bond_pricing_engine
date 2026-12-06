"""Term-sheet model and coupon schedule generation."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import lru_cache
from typing import Any, Mapping, Tuple

from .dates import BDC_NAMES, DAY_COUNTS, Calendar, add_months, is_month_end, year_fraction

_VALID_FREQ = (1, 2, 3, 4, 6, 12)
_HUNDRED = Decimal(100)


def _d(x: Any) -> Decimal:
    return x if isinstance(x, Decimal) else Decimal(str(x))


def _date(x: Any) -> date:
    return x if isinstance(x, date) else date.fromisoformat(x)


@dataclass(frozen=True)
class Bond:
    """Immutable, hashable term sheet (hashability lets us cache schedules)."""

    bond_id: str
    issue: date            # dated date: accrual starts here
    maturity: date
    coupon: Decimal        # annual rate, 0.0575 == 5.75%
    frequency: int = 2
    day_count: str = "30/360US"
    bdc: str = "following"
    eom: bool = False
    redemption: Decimal = _HUNDRED
    holidays: frozenset = frozenset()

    def __post_init__(self) -> None:
        if self.frequency not in _VALID_FREQ:
            raise ValueError(f"frequency must be one of {_VALID_FREQ}")
        if self.day_count not in DAY_COUNTS:
            raise ValueError(f"unknown day_count {self.day_count!r}; use one of {DAY_COUNTS}")
        if self.bdc not in BDC_NAMES:
            raise ValueError(f"unknown bdc {self.bdc!r}; use one of {BDC_NAMES}")
        if self.maturity <= self.issue:
            raise ValueError("maturity must be after issue")
        if self.coupon < 0:
            raise ValueError("coupon must be >= 0")
        if self.redemption <= 0:
            raise ValueError("redemption must be > 0")

    @property
    def calendar(self) -> Calendar:
        return Calendar(self.holidays)

    @staticmethod
    def from_dict(r: Mapping[str, Any]) -> "Bond":
        return Bond(
            bond_id=str(r.get("id", "?")),
            issue=_date(r["issue"]),
            maturity=_date(r["maturity"]),
            coupon=_d(r["coupon"]),
            frequency=int(r.get("frequency", 2)),
            day_count=str(r.get("day_count", "30/360US")),
            bdc=str(r.get("bdc", "following")),
            eom=bool(r.get("eom", False)),
            redemption=_d(r.get("redemption", 100)),
            holidays=frozenset(_date(h) for h in r.get("holidays", ())),
        )


@dataclass(frozen=True)
class Period:
    start: date        # unadjusted accrual start
    end: date          # unadjusted accrual end
    ref_start: date    # regular-period reference (differs from start for a short first stub)
    pay: date          # adjusted payment date
    coupon: Decimal    # cash coupon per 100 face


@dataclass(frozen=True)
class Schedule:
    periods: Tuple[Period, ...]
    ends: Tuple[date, ...]


@lru_cache(maxsize=8192)
def build_schedule(bond: Bond) -> Schedule:
    """Generate periods backward from maturity (standard convention).

    A short first stub is supported: the first period starts at ``issue`` but
    its ICMA reference period is the notional regular period ending at the
    same date. Long first stubs are intentionally not generated.
    """
    step = 12 // bond.frequency
    anchor_eom = bond.eom and is_month_end(bond.maturity)
    dates = [bond.maturity]
    k = 1
    while True:
        d = add_months(bond.maturity, -step * k, anchor_eom)
        if d <= bond.issue:
            break
        dates.append(d)
        k += 1
    notional_start = d
    if dates[-1] != bond.issue:
        dates.append(bond.issue)
    dates.reverse()

    cal = bond.calendar
    periods = []
    for i in range(len(dates) - 1):
        s, e = dates[i], dates[i + 1]
        ref_s = notional_start if i == 0 else s
        frac = year_fraction(bond.day_count, s, e, ref_s, e, bond.frequency)
        cpn = _HUNDRED * bond.coupon * frac
        periods.append(Period(s, e, ref_s, cal.adjust(e, bond.bdc), cpn))
    return Schedule(tuple(periods), tuple(p.end for p in periods))
