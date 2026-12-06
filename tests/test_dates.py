from datetime import date

import pytest
from decimal import Decimal as D

from bondengine.dates import (Calendar, add_months, days_30_360_us, days_30e_360, year_fraction)


def test_add_months_clamps_and_eom():
    assert add_months(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert add_months(date(2023, 1, 31), 1) == date(2023, 2, 28)
    assert add_months(date(2024, 2, 29), 12) == date(2025, 2, 28)
    assert add_months(date(2024, 2, 29), 12, eom=True) == date(2025, 2, 28)
    assert add_months(date(2024, 4, 30), 1, eom=True) == date(2024, 5, 31)
    assert add_months(date(2024, 3, 31), -1) == date(2024, 2, 29)


def test_30_360_us_rules():
    assert days_30_360_us(date(2024, 1, 31), date(2024, 3, 31)) == 60
    assert days_30_360_us(date(2024, 1, 30), date(2024, 3, 31)) == 60
    assert days_30_360_us(date(2024, 1, 29), date(2024, 3, 31)) == 62      # d2 stays 31->only if d1>=30
    # end-of-Feb: both last day of Feb -> d2 becomes 30
    assert days_30_360_us(date(2023, 2, 28), date(2024, 2, 29)) == 360
    assert days_30_360_us(date(2024, 2, 29), date(2024, 8, 31)) == 180


def test_30e_360():
    assert days_30e_360(date(2024, 1, 31), date(2024, 3, 31)) == 60
    assert days_30e_360(date(2024, 1, 29), date(2024, 3, 31)) == 61


def test_act_conventions():
    a, b = date(2024, 1, 1), date(2025, 1, 1)
    assert year_fraction("ACT/360", a, b) == D(366) / D(360)
    assert year_fraction("ACT/365F", a, b) == D(366) / D(365)
    assert year_fraction("ACT/ACT_ISDA", a, b) == D(1)
    # straddling a leap boundary: 2023-07-01 -> 2024-07-01
    v = year_fraction("ACT/ACT_ISDA", date(2023, 7, 1), date(2024, 7, 1))
    assert v == D(184) / D(365) + D(182) / D(366)


def test_icma_full_period_is_one_over_freq():
    s, e = date(2024, 2, 15), date(2024, 8, 15)
    assert year_fraction("ACT/ACT_ICMA", s, e, s, e, 2) == D(1) / D(2)
    mid = date(2024, 5, 15)
    half = year_fraction("ACT/ACT_ICMA", s, mid, s, e, 2)
    assert 0 < half < D(1) / D(2)


def test_unknown_convention_and_reversed_dates():
    with pytest.raises(ValueError):
        year_fraction("BOGUS", date(2024, 1, 1), date(2024, 2, 1))
    with pytest.raises(ValueError):
        year_fraction("ACT/360", date(2024, 2, 1), date(2024, 1, 1))


def test_business_day_conventions():
    cal = Calendar()
    sat = date(2024, 8, 31)          # Saturday, end of month
    assert cal.adjust(sat, "following") == date(2024, 9, 2)
    assert cal.adjust(sat, "modified_following") == date(2024, 8, 30)
    assert cal.adjust(sat, "preceding") == date(2024, 8, 30)
    assert cal.adjust(sat, "unadjusted") == sat
    hol = Calendar(frozenset({date(2024, 9, 2)}))
    assert hol.adjust(sat, "following") == date(2024, 9, 3)
    assert hol.add_business_days(date(2024, 8, 30), 1) == date(2024, 9, 3)
    with pytest.raises(ValueError):
        cal.adjust(sat, "nope")
