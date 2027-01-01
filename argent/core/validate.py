# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Input validation shared by the persistence layer.

Every date stored in the database is an ISO 'YYYY-MM-DD' string and every
query (BETWEEN, LIKE 'YYYY-MM%') relies on that, so dates are validated at
the persistence boundary with a strict format plus calendar check.
date.fromisoformat alone is NOT strict enough (it also accepts '20260115'
and ISO week dates like '2026-W03-1', which silently break every report).
"""

from __future__ import annotations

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
