"""Input validation shared by the persistence layer.

Every date stored in the database is an ISO 'YYYY-MM-DD' string and every
query (BETWEEN, LIKE 'YYYY-MM%') relies on that, so dates are validated at
the persistence boundary with a strict format plus calendar check.
date.fromisoformat alone is NOT strict enough (it also accepts '20260115'
and ISO week dates like '2026-W03-1', which silently break every report).
"""

from __future__ import annotations

import math
import re
from datetime import date

_ISO_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def check_iso_date(value: str, what: str = "date") -> str:
    if not isinstance(value, str) or not _ISO_RE.match(value):
        raise ValueError(f"invalid {what}: {value!r} (expected YYYY-MM-DD)")
    try:
        date.fromisoformat(value)
    except ValueError:
        raise ValueError(f"invalid {what}: {value!r} (not a real calendar date)")
    return value


def check_cents(amount: int, what: str = "amount", positive: bool = False) -> int:
    if not isinstance(amount, int) or isinstance(amount, bool):
        raise ValueError(f"{what} must be an integer number of cents")
    if positive and amount <= 0:
        raise ValueError(f"{what} must be positive")
    return amount


def check_price(price: int | float, what: str = "price",
                positive: bool = False) -> int | float:
    """A price per unit, in cents. Unlike an amount it may be fractional:
    unit trusts are quoted to four or more decimals (R1.2345 = 123.45 cents).
    Only units * price is rounded to whole cents."""
    if isinstance(price, bool) or not isinstance(price, (int, float)) \
            or not math.isfinite(price):
        raise ValueError(f"{what} must be a finite number of cents")
    if positive and price <= 0:
        raise ValueError(f"{what} must be positive")
    if price < 0:
        raise ValueError(f"{what} cannot be negative")
    return price
