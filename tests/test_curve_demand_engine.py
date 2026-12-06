import json
from datetime import date
from decimal import Decimal as D, localcontext

import pytest

from bondengine import Bond, ZeroCurve, fit_demand, price_batch, price_from_curve, price_record, z_spread, digest
from bondengine.datagen import generate
from bondengine.pricing import CTX


def mk(**kw):
    base = dict(bond_id="t", issue=date(2020, 1, 15), maturity=date(2025, 1, 15), coupon=D("0.05"), frequency=2, day_count="30/360US", bdc="unadjusted")
    base.update(kw)
    return Bond(**base)


# ------------------------------------------------------------------ curve
def test_flat_curve_matches_closed_form():
    r = D("0.03")
    curve = ZeroCurve((D(1), D(10)), (r, r))
    b = mk()
    clean, dirty, acc = price_from_curve(b, date(2020, 1, 15), curve)
    from bondengine.bond import build_schedule
    periods = build_schedule(b).periods
    with localcontext(CTX):
        exp = sum(((p.coupon + (100 if i == len(periods) - 1 else 0)) * (-r * D((p.pay - date(2020, 1, 15)).days) / 365).exp()
                   for i, p in enumerate(periods)), D(0))
    assert abs(dirty - exp) < D("1e-25")


def test_curve_interpolation_nodes_and_flat_extrapolation():
    c = ZeroCurve((D(1), D(2), D(5)), (D("0.02"), D("0.03"), D("0.04")))
    assert c.zero(D(2)) == D("0.03") and c.zero(D("0.1")) == D("0.02") and c.zero(D(9)) == D("0.04")
    # log-linear DF: r(t)*t linear between nodes -> forward rates between nodes constant
    t = D("1.5")
    assert abs(c.zero(t) * t - (D("0.02") + D("0.06")) / 2) < D("1e-28")
    with pytest.raises(ValueError):
        ZeroCurve((D(2), D(1)), (D("0.01"), D("0.02")))


def test_z_spread_roundtrip_and_monotone():
    c = ZeroCurve((D(1), D(3), D(10)), (D("0.025"), D("0.03"), D("0.035")))
    b, v = mk(), date(2021, 5, 3)
    for s in (D("-0.004"), D(0), D("0.0125"), D("0.08")):
        clean = price_from_curve(b, v, c, s)[0]
        assert abs(z_spread(b, v, c, clean) - s) < D("1e-18")
    lo = price_from_curve(b, v, c, D("0.01"))[0]
    hi = price_from_curve(b, v, c, D("0.02"))[0]
    assert lo > hi


# ----------------------------------------------------------------- demand
def test_fit_demand_recovers_constant_elasticity_exactly():
    obs = [(D(p), D(1000) * (D(p) / 100) ** D("-1.7")) for p in ("96", "98", "100", "102", "105")]
    c = fit_demand(obs)
    assert abs(c.elasticity - D("-1.7")) < D("1e-20") and c.r_squared > D("0.999999999")
    assert c.revenue_regime() == "elastic"
    with localcontext(CTX):
        assert abs(c.quantity(c.clearing_price(D(1234))) - 1234) < D("1e-18")


def test_clearing_price_monotone_in_quantity():
    c = fit_demand([(D(99), D(1200)), (D(100), D(1000)), (D(101), D(850))])
    qs = [D(q) for q in (500, 800, 1000, 1500, 3000)]
    ps = [c.clearing_price(q) for q in qs]
    assert all(a > b for a, b in zip(ps, ps[1:]))


@pytest.mark.parametrize("obs", [
    [(D(100), D(10))], [(D(100), D(10)), (D(100), D(12))], [(D(100), D(10)), (D(101), D(12))],
    [(D(-1), D(10)), (D(101), D(12))], [(D(100), D(0)), (D(101), D(12))],
])
def test_demand_rejects_degenerate_or_upward_sloping_inputs(obs):
    with pytest.raises(ValueError):
        fit_demand(obs)


# ----------------------------------------------------------------- engine
def test_batch_is_deterministic_across_worker_counts():
    recs = generate(700, seed=9)
    a = price_batch(recs, workers=1, chunksize=64)
    b = price_batch(recs, workers=2, chunksize=64)
    c = price_batch(recs, workers=2, chunksize=17)
    assert a == b == c and digest(a) == digest(b)
    assert [r["id"] for r in a] == [r["id"] for r in recs]


def test_batch_repeat_runs_identical():
    recs = generate(200, seed=1)
    assert digest(price_batch(recs)) == digest(price_batch(recs))


def test_bad_record_is_isolated():
    recs = generate(5, seed=2)
    recs[2]["maturity"] = "not-a-date"
    recs[3]["quote_type"] = "weird"
    out = price_batch(recs)
    assert "error" in out[2] and "error" in out[3]
    assert all("error" not in o for o in (out[0], out[1], out[4]))


def test_price_and_yield_quote_agree():
    r = generate(1, seed=4)[0]
    r.pop("demand", None)
    r["quote_type"], r["quote"] = "yield", "0.052"
    ry = price_record(r)
    r2 = dict(r, quote_type="price", quote=ry["clean"])
    rp = price_record(r2)
    assert abs(D(rp["ytm"]) - D("0.052")) < D("1e-8")


def test_json_float_inputs_are_parsed_without_binary_error():
    raw = '{"id":"x","issue":"2020-01-15","maturity":"2030-01-15","coupon":0.05,"settlement":"2020-01-15","quote_type":"yield","quote":0.05}'
    rec = json.loads(raw, parse_float=D)
    out = price_record(rec)
    assert out["clean"] == "100.0000000000" and out["accrued"] == "0.0000000000"
    assert not any("E" in v for k, v in out.items() if k != "id")   # no scientific notation anywhere


def test_demand_block_in_record():
    r = generate(1, seed=4)[0]
    assert r["demand"]
    out = price_record(r)
    assert D(out["elasticity"]) < 0 and "demand_clearing_price" in out
