"""Price elasticity of demand from order-book / auction observations.

Constant-elasticity demand  Q(P) = Q0 * (P/P0)^eps, eps < 0.
eps is the OLS slope of ln Q on ln P, which is exact for that family.
"""
from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal, localcontext
from typing import Sequence, Tuple

from .pricing import CTX

Obs = Tuple[Decimal, Decimal]  # (price per 100, quantity demanded)


@dataclass(frozen=True)
class DemandCurve:
    elasticity: Decimal
    p0: Decimal
    q0: Decimal
    r_squared: Decimal

    def quantity(self, price: Decimal) -> Decimal:
        with localcontext(CTX):
            return self.q0 * (price / self.p0) ** self.elasticity

    def clearing_price(self, target_qty: Decimal) -> Decimal:
        """Price at which demanded quantity equals ``target_qty`` (monotone: more qty, lower price)."""
        if target_qty <= 0:
            raise ValueError("target quantity must be positive")
        with localcontext(CTX):
            return self.p0 * (target_qty / self.q0) ** (Decimal(1) / self.elasticity)

    def revenue_regime(self) -> str:
        return "elastic" if abs(self.elasticity) > 1 else ("unit" if abs(self.elasticity) == 1 else "inelastic")


def fit_demand(obs: Sequence[Obs]) -> DemandCurve:
    if len(obs) < 2:
        raise ValueError("need at least two (price, quantity) observations")
    if any(p <= 0 or q <= 0 for p, q in obs):
        raise ValueError("prices and quantities must be positive")
    if len({p for p, _ in obs}) < 2:
        raise ValueError("need at least two distinct prices")
    with localcontext(CTX):
        xs = [p.ln() for p, _ in obs]
        ys = [q.ln() for _, q in obs]
        n = Decimal(len(obs))
        mx, my = sum(xs) / n, sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        syy = sum((y - my) ** 2 for y in ys)
        eps = sxy / sxx
        if eps >= 0:
            raise ValueError("non-negative elasticity: data is not a downward-sloping demand curve")
        r2 = (sxy * sxy) / (sxx * syy) if syy != 0 else Decimal(1)
        p0 = (mx).exp()
        q0 = (my).exp()
        return DemandCurve(eps, p0, q0, r2)
