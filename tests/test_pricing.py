"""Invariant, oracle and edge-case tests for the pricing core."""
import random
from datetime import date, timedelta
from decimal import Decimal as D, localcontext

import pytest

from bondengine import (Bond, accrued_interest, analytics_from_price, analytics_from_yield,
                        price_from_yield, yield_from_price)
from bondengine.datagen import generate
from bondengine.pricing import CTX


def mk(**kw):
    base = dict(bond_id="t", issue=date(2020, 1, 15), maturity=date(2030, 1, 15), coupon=D("0.05"), frequency=2, day_count="30/360US")
    base.update(kw)
    return Bond(**base)


# ---------------------------------------------------------------- oracles
def test_excel_price_documented_example():
    # Excel PRICE(2008-02-15, 2017-11-15, 5.75%, 6.5%, 100, 2, 0) = 94.63436162
    b = mk(issue=date(2007, 11, 15), maturity=date(2017, 11, 15), coupon=D("0.0575"))
    clean, dirty, acc = price_from_yield(b, date(2008, 2, 15), D("0.065"))
    assert abs(clean - D("94.63436162")) < D("1e-8")
    assert acc == D("1.4375")


def test_excel_yield_documented_example():
    b = mk(issue=date(2007, 11, 15), maturity=date(2016, 11, 15), coupon=D("0.0575"))
    y = yield_from_price(b, date(2008, 2, 15), D("95.04287"))
    assert abs(y - D("0.065")) < D("1e-7")


def float_oracle(coupon, y, f, n, w):
    """Independent plain-float implementation for a regular bond (w = fraction left in period)."""
    c = 100 * coupon / f
    return sum((c + (100 if k == n - 1 else 0)) / (1 + y / f) ** (w + k) for k in range(n))


def test_independent_float_oracle_agreement():
    b = mk()
    s = date(2020, 1, 15)  # on coupon date: w = 1, N = 20
    dirty = price_from_yield(b, s, D("0.063"))[1]
    assert abs(float(dirty) - float_oracle(0.05, 0.063, 2, 20, 1.0)) < 1e-9


# ---------------------------------------------------------------- invariants
def test_par_price_on_coupon_date_when_yield_equals_coupon():
    for f in (1, 2, 4, 12):
        b = mk(frequency=f, coupon=D("0.0425"))
        clean, dirty, acc = price_from_yield(b, b.issue, D("0.0425"))
        assert abs(clean - 100) < D("1e-25") and acc == 0 and dirty == clean


def test_zero_coupon_closed_form():
    b = mk(coupon=D(0), maturity=date(2025, 1, 15), frequency=2)
    clean = price_from_yield(b, date(2020, 1, 15), D("0.04"))[0]
    assert abs(clean - 100 / D("1.02") ** 10) < D("1e-25")


def test_clean_plus_accrued_is_dirty_and_accrued_bounds():
    for r in generate(300, seed=3):
        b = Bond.from_dict(r)
        s = date.fromisoformat(r["settlement"])
        clean, dirty, acc = price_from_yield(b, s, D("0.05"))
        with localcontext(CTX):                         # evaluate at engine precision (34 digits)
            assert abs(clean + acc - dirty) < D("1e-30")   # identity up to one ulp
        assert acc >= 0
        # accrued never exceeds one full coupon of the current period
        from bondengine.bond import build_schedule
        per = [p for p in build_schedule(b).periods if p.end > s][0]
        assert acc <= per.coupon + D("1e-25")


def test_accrued_zero_on_coupon_date_and_ex_flow():
    b = mk()
    for k in (1, 5, 19):
        d = date(2020 + k // 2, 1 if k % 2 == 0 else 7, 15)
        assert accrued_interest(b, d) == 0


def test_price_strictly_decreasing_in_yield():
    b = mk(day_count="ACT/ACT_ICMA")
    s = date(2022, 4, 3)
    ys = [D(x) / 1000 for x in range(-20, 200, 5)]
    ps = [price_from_yield(b, s, y)[0] for y in ys]
    assert all(a > c for a, c in zip(ps, ps[1:]))


def test_roundtrip_yield_price_yield_random_universe():
    worst = D(0)
    for r in generate(400, seed=11):
        b = Bond.from_dict(r)
        s = date.fromisoformat(r["settlement"])
        y0 = D(str(random.Random(r["id"]).uniform(-0.01, 0.20)))
        clean = price_from_yield(b, s, y0)[0]
        y1 = yield_from_price(b, s, clean)
        worst = max(worst, abs(y1 - y0))
    assert worst < D("1e-15")


def test_dv01_convexity_match_finite_differences():
    for r in generate(120, seed=5):
        b = Bond.from_dict(r)
        s = date.fromisoformat(r["settlement"])
        y = D("0.045")
        h = D("1e-6")
        a = analytics_from_yield(b, s, y)
        up, dn = price_from_yield(b, s, y + h)[1], price_from_yield(b, s, y - h)[1]
        mid = a.dirty
        fd_dp = (up - dn) / (2 * h)
        fd_d2 = (up - 2 * mid + dn) / (h * h)
        assert abs(-a.dv01 * 10000 - fd_dp) <= D("1e-8") * (1 + abs(fd_dp))
        assert abs(a.convexity * mid - fd_d2) <= D("1e-4") * (1 + abs(fd_d2))
        assert a.modified > 0 and a.macaulay > 0


def test_macaulay_modified_relation_and_bounds():
    b = mk()
    a = analytics_from_yield(b, date(2021, 3, 9), D("0.05"))
    assert abs(a.modified - a.macaulay / (1 + D("0.05") / 2)) < D("1e-25")
    assert a.macaulay < D("9")   # < time to maturity


# ---------------------------------------------------------------- edge cases
def test_settlement_in_final_period_uses_simple_yield():
    b = mk(maturity=date(2030, 1, 15))
    s = date(2029, 11, 1)
    clean, dirty, acc = price_from_yield(b, s, D("0.06"))
    w = 1 - acc / D("2.5")
    assert abs(dirty - D("102.5") / (1 + w * D("0.03"))) < D("1e-25")
    y = yield_from_price(b, s, clean)
    assert abs(y - D("0.06")) < D("1e-18")
    a = analytics_from_yield(b, s, D("0.06"))
    up, dn = price_from_yield(b, s, D("0.06") + D("1e-7"))[1], price_from_yield(b, s, D("0.06") - D("1e-7"))[1]
    assert abs(a.dv01 * 10000 + (up - dn) / D("2e-7")) < D("1e-7")


def test_settlement_day_before_maturity():
    b = mk()
    a = analytics_from_yield(b, date(2030, 1, 14), D("0.05"))
    assert a.dirty > 100 and a.macaulay > 0


def test_negative_yield_supported():
    b = mk(coupon=D("0.01"))
    clean = price_from_yield(b, b.issue, D("-0.005"))[0]
    assert clean > 100
    assert abs(yield_from_price(b, b.issue, clean) - D("-0.005")) < D("1e-18")


def test_short_stub_settlement_inside_stub():
    b = mk(issue=date(2020, 3, 1), day_count="ACT/ACT_ICMA")
    clean, dirty, acc = price_from_yield(b, date(2020, 5, 1), D("0.05"))
    assert 0 < acc < D("2.5")
    assert abs(yield_from_price(b, date(2020, 5, 1), clean) - D("0.05")) < D("1e-18")


def test_redemption_premium_and_all_day_counts():
    for dc in ("ACT/360", "ACT/365F", "30/360US", "30E/360", "ACT/ACT_ISDA", "ACT/ACT_ICMA"):
        b = mk(day_count=dc, redemption=D(105))
        clean = price_from_yield(b, date(2022, 6, 20), D("0.05"))[0]
        assert abs(yield_from_price(b, date(2022, 6, 20), clean) - D("0.05")) < D("1e-18")


@pytest.mark.parametrize("settle", [date(2019, 12, 31), date(2030, 1, 15), date(2031, 1, 1)])
def test_invalid_settlement_rejected(settle):
    with pytest.raises(ValueError):
        price_from_yield(mk(), settle, D("0.05"))


def test_bad_quotes_rejected():
    b, s = mk(), date(2022, 1, 1)
    for bad in (D(0), D(-5)):
        with pytest.raises(ValueError):
            yield_from_price(b, s, bad)
    with pytest.raises(ValueError):
        yield_from_price(b, s, D("1e80"))
    with pytest.raises(ValueError):
        price_from_yield(b, s, D("-2.5"))


def test_analytics_from_price_consistent():
    b, s = mk(), date(2022, 1, 1)
    clean = price_from_yield(b, s, D("0.07"))[0]
    a = analytics_from_price(b, s, clean)
    assert abs(a.ytm - D("0.07")) < D("1e-18") and a.clean == clean
