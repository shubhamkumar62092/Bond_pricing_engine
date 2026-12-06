from datetime import date
from decimal import Decimal as D

import pytest

from bondengine.bond import Bond, build_schedule


def mk(**kw):
    base = dict(bond_id="t", issue=date(2020, 1, 15), maturity=date(2030, 1, 15), coupon=D("0.05"), frequency=2, day_count="30/360US")
    base.update(kw)
    return Bond(**base)


def test_regular_schedule_structure():
    s = build_schedule(mk())
    assert len(s.periods) == 20
    assert s.periods[0].start == date(2020, 1, 15) and s.periods[-1].end == date(2030, 1, 15)
    for a, b in zip(s.periods, s.periods[1:]):
        assert a.end == b.start
    assert all(p.coupon == D("2.5") for p in s.periods)


def test_short_first_stub():
    s = build_schedule(mk(issue=date(2020, 3, 1)))
    assert s.periods[0].start == date(2020, 3, 1) and s.periods[0].end == date(2020, 7, 15)
    assert s.periods[0].ref_start == date(2020, 1, 15)
    assert s.periods[0].coupon < D("2.5")  # ICMA/30-360 stub is proportionally shorter


def test_eom_anchor_and_leap_february():
    s = build_schedule(mk(issue=date(2023, 2, 28), maturity=date(2025, 2, 28), eom=True, frequency=4, day_count="ACT/ACT_ICMA"))
    ends = [p.end for p in s.periods]
    assert ends == [date(2023, 5, 31), date(2023, 8, 31), date(2023, 11, 30), date(2024, 2, 29),
                    date(2024, 5, 31), date(2024, 8, 31), date(2024, 11, 30), date(2025, 2, 28)]


def test_payment_dates_are_business_days():
    s = build_schedule(mk(bdc="modified_following"))
    assert all(p.pay.weekday() < 5 for p in s.periods)


def test_unadjusted_keeps_weekend_payment():
    s = build_schedule(mk(issue=date(2020, 2, 15), maturity=date(2022, 2, 15), bdc="unadjusted"))
    assert any(p.pay.weekday() >= 5 for p in s.periods)
    assert all(p.pay == p.end for p in s.periods)


def test_zero_coupon():
    s = build_schedule(mk(coupon=D(0)))
    assert all(p.coupon == 0 for p in s.periods)


@pytest.mark.parametrize("kw", [
    dict(frequency=5), dict(day_count="X"), dict(bdc="X"), dict(maturity=date(2020, 1, 15)),
    dict(coupon=D("-0.01")), dict(redemption=D(0)),
])
def test_invalid_term_sheets_rejected(kw):
    with pytest.raises(ValueError):
        mk(**kw)
