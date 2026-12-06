"""High-precision, deterministic bond pricing engine."""
from .bond import Bond, build_schedule
from .curve import ZeroCurve, price_from_curve, z_spread
from .demand import DemandCurve, fit_demand
from .engine import digest, price_batch, price_record
from .pricing import (
    Analytics,
    accrued_interest,
    analytics_from_price,
    analytics_from_yield,
    price_from_yield,
    yield_from_price,
)

__all__ = [
    "Bond", "build_schedule", "ZeroCurve", "price_from_curve", "z_spread", "DemandCurve", "fit_demand",
    "digest", "price_batch", "price_record", "Analytics", "accrued_interest", "analytics_from_price",
    "analytics_from_yield", "price_from_yield", "yield_from_price",
]
__version__ = "1.0.0"
