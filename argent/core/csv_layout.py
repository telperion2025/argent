"""Work out how a bank laid out its CSV file.

Banks put account details above the table, leave out the column names, or use
a format of their own. This module finds the table and says which column holds
what, so that the import dialog can start from a sensible mapping.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import date as _date
from itertools import permutations, product
from typing import Optional

from .importers import (
    ImportError_, _money_to_cents, _parse_date, parse_csv, read_csv_rows,
    sniff_dialect,
)

# Column names per field, best first. A name that is exactly one of these wins
# over a name that only contains one.
NAMES = {
    "date": ("transaction date", "trn date", "date", "effective date",
             "posting date", "value date"),
    "payee": ("payee", "description", "transaction description", "details",
              "narrative", "name"),
    "amount": ("amount", "value", "total"),
    "debit": ("debit", "money out", "withdrawal", "paid out"),
    "credit": ("credit", "money in", "deposit", "paid in"),
    "memo": ("memo", "reference", "narrative"),
    "category": ("category",),
    "balance": ("balance",),
    "fee": ("fee", "service fee", "accrued charges"),
}
# A name that contains one of these is not that field after all.
NOT_NAMES = {
    "payee": ("account",),
    "amount": ("date", "debit", "credit", "fee", "balance", "money"),
    "debit": ("date",), "credit": ("date",),
    "balance": ("available",),
    "category": ("parent",),
}


@dataclass
class Layout:
    delimiter: str = ","
    top: int = 0             # the line where the table starts
    has_header: bool = True  # whether that line holds the column names
    names: list = field(default_factory=list)    # one per column
    columns: dict = field(default_factory=dict)  # field: column index
    fee_ignored: str = ""    # a column of charges that may not be counted


def _is_date(cell: str) -> bool:
    try:
        _parse_date(cell, "dmy")
        return True
    except ImportError_:
        return False


def _cents(cell: str) -> Optional[int]:
    try:
        return _money_to_cents(cell)
    except ImportError_:
        return None


# ---- FNB's own statement format ---------------------------------------------

def plain_csv(text: str) -> str:
    """Rewrite FNB's statement CSV as an ordinary table; other text is
    returned as it is.

    In that format the first cell of a line says what the line is: 2 is the
    account, 3 the statement with its period, 5 a transaction. Transactions
    are dated '25 Sep', so the year has to come from the period."""
    try:
        rows = read_csv_rows(text, ",")
    except csv.Error:
        return text
    rows = [[c.strip("'\" ") for c in r] for r in rows]
    entries = [r for r in rows if r[0] == "5" and len(r) >= 8
               and re.match(r"^\d{1,2} [A-Za-z]{3,9}$", r[2])]
    if not entries or not all(r[0].isdigit() for r in rows):
        return text
    period = next(([c for c in r[1:] if _is_date(c) and not c.isdigit()]
                   for r in rows if r[0] == "3"), [])
    if len(period) < 2:
        raise ImportError_("This FNB statement does not say which period it "
                           "covers, so its dates have no year")
    start, end = (_parse_date(c, "dmy") for c in period[:2])
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["Date", "Description", "Reference", "Amount", "Balance",
                     "Accrued Charges"])
    for r in entries:
        kind, text1, text2 = r[3:6]
        writer.writerow([
            _date_within(r[2], start, end),
            text1 or kind or text2,
            " ".join(t for t in (kind if text1 else "", text2) if t),
            r[6], r[7], r[8] if len(r) > 8 else ""])
    return out.getvalue()


def _date_within(day_and_month: str, start: str, end: str) -> str:
    """Give a date like '25 Sep' the year that puts it in the period."""
    for year in range(int(start[:4]), int(end[:4]) + 1):
        try:
            iso = _parse_date(f"{day_and_month} {year}", "dmy")
        except ImportError_:  # 29 Feb of another year
            continue
        if start <= iso <= end:
            return iso
    raise ImportError_(f"{day_and_month!r} is outside the statement's period, "
                       f"{start} to {end}")


# ---- Finding the table --------------------------------------------------------

def _match_names(names: list[str]) -> dict:
    """Guess the columns from their names."""
    low = [n.strip().lower() for n in names]
    found: dict[str, int] = {}
    for key, wanted in NAMES.items():
        def usable(i):
            if any(w in low[i] for w in NOT_NAMES.get(key, ())):
                return False
            # the memo is a second description, never the same one again
            return not (key == "memo" and i == found.get("payee"))
        candidates = [i for w in wanted for i, n in enumerate(low) if n == w]
        candidates += [i for w in wanted for i, n in enumerate(low) if w in n]
        candidates = [i for i in candidates if usable(i)]
        if candidates:
            found[key] = candidates[0]
    # A single "Debit/Credit" column holds a marker, not an amount.
    if "debit" in found and found["debit"] == found.get("credit"):
        del found["debit"], found["credit"]
    return found


def _is_heading(row: list[str]) -> bool:
    if any(_is_date(c) for c in row):
        return False
    found = _match_names(row)
    return "date" in found and any(k in found
                                   for k in ("amount", "debit", "credit"))


def _agreeing(amounts: list, balances: list) -> int:
    """How often a balance follows from the one before it and the amount,
    with the oldest or the newest transaction first."""
    pairs = range(1, len(amounts))
    oldest = sum(balances[i] - balances[i - 1] == amounts[i] for i in pairs)
    newest = sum(balances[i - 1] - balances[i] == amounts[i - 1] for i in pairs)
    return max(oldest, newest)


def _follows(amounts: list, balances: list) -> bool:
    """Whether the balances run on by the amounts."""
    return (len(amounts) > 1 and any(amounts)
            and _agreeing(amounts, balances) >= 0.9 * (len(amounts) - 1))


def _match_contents(rows: list[list[str]]) -> dict:
    """Guess the columns from what is in them."""
    width = max(len(r) for r in rows)
    rows = [r + [""] * (width - len(r)) for r in rows]
    day = max(range(width), key=lambda i: sum(_is_date(r[i]) for r in rows))
    rows = [r for r in rows if _is_date(r[day])]
    if not rows:
        return {}
    if all(r[0] == "HIST" for r in rows) and day == 1 and width >= 6:
        # Standard Bank: HIST, date, (blank), amount, type, description, ...
        return {"date": 1, "amount": 3, "memo": 4, "payee": 5}
    found = {"date": day}
    money, words = {}, []
    for i in range(width):
        cells = [r[i] for r in rows]
        if i == day or not any(cells):
            continue
        cents = [_cents(c) for c in cells]
        if None not in cents:
            money[i] = cents
        elif not all(_is_date(c) for c in cells):
            words.append(i)
    for sign, (a, b) in product((1, -1), permutations(money, 2)):
        if _follows([sign * c for c in money[a]], money[b]):
            found["amount"], found["balance"] = a, b
            break
    else:
        if money:
            # Reference numbers have neither a minus nor cents.
            found["amount"] = max(money, key=lambda i: (
                any(c < 0 for c in money[i]),
                any(re.search(r"[.,]\d\d?$", r[i]) for r in rows), -i))
    # The description differs from line to line more than anything else.
    words.sort(key=lambda i: (-len({r[i] for r in rows}),
                              -sum(len(r[i]) for r in rows)))
    if words:
        found["payee"] = words[0]
    if len(words) > 1 and len({r[words[1]] for r in rows}) > 1:
        found["memo"] = words[1]
    return found


def _fee_counts(text: str, layout: Layout, date_pref: str) -> Optional[bool]:
    """Whether the charges in the fee column come on top of the amounts,
    going by the running balance. None if the file does not show it."""
    def agreeing(columns):
        try:
            rows = parse_csv(text, columns, layout.has_header,
                             layout.delimiter, date_pref, layout.top)
        except ImportError_:
            return 0
        rows = [r for r in rows if "balance_cents" in r]
        return _agreeing([r["amount_cents"] for r in rows],
                         [r["balance_cents"] for r in rows])
    alone = agreeing({k: v for k, v in layout.columns.items() if k != "fee"})
    with_fee = agreeing(layout.columns)
    return None if alone == with_fee else with_fee > alone


def find_layout(text: str, date_pref: str = "dmy") -> Layout:
    """Find the table in a CSV file, and the columns in the table."""
    layout = Layout(delimiter=sniff_dialect(text[:2000]))
    rows = read_csv_rows(text, layout.delimiter)
    if not rows:
        return layout
    heading = next((i for i, r in enumerate(rows[:50]) if _is_heading(r)), None)
    if heading is not None:
        layout.top = heading
        layout.columns = _match_names(rows[heading])
    else:
        first = next((i for i, r in enumerate(rows)
                      if any(_is_date(c) for c in r)
                      and sum(_cents(c) is not None for c in r) >= 1
                      and len([c for c in r if c]) >= 3), None)
        if first is None:
            layout.columns = {"date": 0, **_match_names(rows[0])}
        else:
            layout.columns = _match_contents(rows[first:])
            above = rows[first - 1] if first else []
            # names we do not know still are names if they sit on the columns
            layout.has_header = bool(above) and all(
                i < len(above) and above[i] and _cents(above[i]) is None
                for i in (layout.columns.get("date", 0),
                          layout.columns.get("amount", 0)))
            layout.top = first - 1 if layout.has_header else first
    width = max(len(r) for r in rows[layout.top:])
    names = rows[layout.top] if layout.has_header else []
    layout.names = [names[i] if i < len(names) else "" for i in range(width)]

    fee = layout.columns.get("fee")
    if fee is not None:
        charged = any(_cents(r[fee]) for r in rows[layout.top + 1:]
                      if fee < len(r))
        counts = _fee_counts(text, layout, date_pref) if charged else False
        if not counts:
            del layout.columns["fee"]
            if counts is None:
                layout.fee_ignored = layout.names[fee]
    return layout


# ---- Checking the result -----------------------------------------------------

def check_signs(rows: list[dict]) -> Optional[str]:
    """Compare the amounts with the bank's running balance: "right",
    "reversed", or None if the balance is missing or does not run on."""
    if len(rows) < 2 or not all("balance_cents" in r for r in rows):
        return None
    amounts = [r["amount_cents"] for r in rows]
    balances = [r["balance_cents"] for r in rows]
    if _follows(amounts, balances):
        return "right"
    if len(rows) > 2 and _follows([-a for a in amounts], balances):
        return "reversed"
    return None
