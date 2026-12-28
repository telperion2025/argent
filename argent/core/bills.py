"""Bills and deposits: recurring items with due dates and posting."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta, timezone
from typing import NamedTuple, Optional

from .repository import Repository
from .validate import check_iso_date, check_cents


class Frequency(NamedTuple):
    label: str
    days: int = 0    # repeats every so many days, or
    months: int = 0  # every so many months; neither for "once" and "semimonthly"


# The choices of Microsoft Money, in its order.
FREQUENCIES = {
    "once": Frequency("Only once"),
    "daily": Frequency("Daily", days=1),
    "weekly": Frequency("Weekly", days=7),
    "biweekly": Frequency("Every other week", days=14),
    "semimonthly": Frequency("Twice a month"),
    "four_weeks": Frequency("Every four weeks", days=28),
    "monthly": Frequency("Monthly", months=1),
    "two_months": Frequency("Every other month", months=2),
    "quarterly": Frequency("Every three months", months=3),
    "four_months": Frequency("Every four months", months=4),
    "semiannual": Frequency("Twice a year", months=6),
    "yearly": Frequency("Yearly", months=12),
    "two_years": Frequency("Every other year", months=24),
}
MAX_ESTIMATE = 12

_ONE_DAY = timedelta(days=1)


class Bills:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    # ---- Adding and changing ------------------------------------------------

    def add_bill(self, name: str, kind: str, payee: str, amount_cents: int,
                 day_of_month: Optional[int], account_id: Optional[int],
                 category_id: Optional[int], **schedule) -> int:
        """Without a start_date the bill is monthly on day_of_month from now
        on. With one, that date is the first due date and day_of_month is not
        used. The other schedule fields are those of _check."""
        fields = self._check({
            "name": name, "kind": kind, "payee": payee,
            "amount_cents": amount_cents, "day_of_month": day_of_month,
            "account_id": account_id, "category_id": category_id, **schedule})
        cur = self.conn.execute(
            f"INSERT INTO bills ({', '.join(fields)}) "
            f"VALUES ({', '.join('?' * len(fields))})", tuple(fields.values()))
        self.conn.commit()
        return cur.lastrowid

    def update_bill(self, bill_id: int, **changes) -> None:
        """Change any of a bill's fields. A new start_date is the next date it
        is due; a new frequency counts from there, or from the current due
        date."""
        old = self._get(bill_id)
        if ("frequency" in changes and changes["frequency"] != old["frequency"]
                and "start_date" not in changes):
            due = self.oldest_unposted(old)
            if due is None:
                raise ValueError("this bill has ended. Give it a new due date.")
            changes["start_date"] = due.isoformat()
        restart = "start_date" in changes
        fields = self._check({**{k: old[k] for k in _FIELDS}, **changes})
        if restart:
            fields["last_posted"] = ""
        self.conn.execute(
            f"UPDATE bills SET {', '.join(k + ' = ?' for k in fields)} WHERE id = ?",
            (*fields.values(), bill_id))
        self.conn.commit()

    @staticmethod
    def _check(fields: dict) -> dict:
        """Validate a complete set of bill fields and fill in the defaults."""
        f = {"frequency": "monthly", "start_date": None, "end_date": None,
             "auto_days": None, "varies": 0, "estimate_from": None,
             "transfer_account_id": None, **fields}
        if set(f) != set(_FIELDS):
            raise TypeError(f"unknown bill field in {sorted(set(f) - set(_FIELDS))}")
        f["name"], f["payee"] = f["name"].strip(), f["payee"].strip()
        if f["kind"] not in ("bill", "deposit"):
            raise ValueError("kind must be 'bill' or 'deposit'")
        if not f["name"]:
            raise ValueError("bill name required")
        check_cents(f["amount_cents"], "bill amount", positive=True)
        if f["frequency"] not in FREQUENCIES:
            raise ValueError(f"unknown frequency: {f['frequency']!r}")
        if f["start_date"] is not None:
            check_iso_date(f["start_date"], "due date")
            f["day_of_month"] = int(f["start_date"][8:])
        elif f["frequency"] != "monthly":
            raise ValueError("a due date is required")
        if f["day_of_month"] is None or not 1 <= f["day_of_month"] <= 31:
            raise ValueError("day_of_month must be 1-31")
        if f["end_date"] is not None:
            check_iso_date(f["end_date"], "end date")
            if f["start_date"] and f["end_date"] < f["start_date"]:
                raise ValueError("the end date is before the due date")
        if f["auto_days"] is not None:
            if not 0 <= f["auto_days"] <= 365:
                raise ValueError("days before the due date must be 0-365")
            if f["account_id"] is None:
                raise ValueError("choose an account to enter this bill automatically")
        if f["estimate_from"] is not None \
                and not 1 <= f["estimate_from"] <= MAX_ESTIMATE:
            raise ValueError(f"an estimate uses the last 1 to {MAX_ESTIMATE} payments")
        f["varies"] = int(bool(f["varies"] or f["estimate_from"]))
        if f["transfer_account_id"] is not None:
            if f["account_id"] is None:
                raise ValueError("a transfer needs both accounts")
            if f["transfer_account_id"] == f["account_id"]:
                raise ValueError("cannot transfer to the same account")
            f["category_id"] = None
        return f

    # ---- Queries --------------------------------------------------------------

    def _get(self, bill_id: int) -> sqlite3.Row:
        row = self.conn.execute(
            "SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
        if row is None:
            raise ValueError("bill not found")
        return row

    def bills(self, active_only: bool = True) -> list[sqlite3.Row]:
        sql = "SELECT * FROM bills"
        if active_only:
            sql += " WHERE active = 1"
        sql += " ORDER BY day_of_month, name"
        return self.conn.execute(sql).fetchall()

    def next_due(self, bill: sqlite3.Row, today: Optional[date] = None) -> Optional[date]:
        """Next occurrence on or after today that was not posted or skipped,
        or None if the bill has ended."""
        day = today or date.today()
        if bill["last_posted"]:
            day = max(day, date.fromisoformat(bill["last_posted"]) + _ONE_DAY)
        return _occurrence(bill, day)

    def oldest_unposted(self, bill: sqlite3.Row,
                        today: Optional[date] = None) -> Optional[date]:
        """The occurrence to deal with next: the oldest one that was neither
        posted nor skipped. Unlike next_due it can be in the past (overdue).
        Months from before the bill was entered are never overdue. None if
        the bill has ended."""
        if bill["last_posted"]:
            since = date.fromisoformat(bill["last_posted"])
        elif bill["start_date"]:
            since = date.fromisoformat(bill["start_date"])
        else:
            # created_at is UTC; due dates are local calendar dates
            created = datetime.fromisoformat(bill["created_at"]).replace(
                tzinfo=timezone.utc).astimezone().date()
            since = min(created, today or date.today())
        return self.next_due(bill, since)

    def expected_amount(self, bill: sqlite3.Row) -> int:
        """The amount of the next occurrence, always positive."""
        if bill["estimate_from"]:
            past = [abs(r["amount_cents"]) for r in self.conn.execute(
                "SELECT amount_cents FROM transactions WHERE bill_id = ? "
                "AND amount_cents != 0 ORDER BY date DESC, id DESC LIMIT ?",
                (bill["id"], bill["estimate_from"]))]
            if past:
                return max(1, round(sum(past) / len(past)))
        return bill["amount_cents"]

    def upcoming(self, within_days: Optional[int] = 31,
                 today: Optional[date] = None) -> list[dict]:
        """Active bills due within N days or overdue (negative days_away),
        each at its oldest unposted occurrence. None lists every bill, ended
        ones last with due and days_away None."""
        today = today or date.today()
        out = []
        for b in self.bills():
            due = self.oldest_unposted(b, today)
            if within_days is not None and (
                    due is None or (due - today).days > within_days):
                continue
            amount = self.expected_amount(b)
            out.append({
                "id": b["id"],
                "name": b["name"],
                "kind": b["kind"],
                "payee": b["payee"],
                "amount_cents": -amount if b["kind"] == "bill" else amount,
                "due": due.isoformat() if due else None,
                "days_away": (due - today).days if due else None,
                "account_id": b["account_id"],
                "category_id": b["category_id"],
                "transfer_account_id": b["transfer_account_id"],
                "frequency": b["frequency"],
                "varies": bool(b["varies"]),
                "auto_days": b["auto_days"],
            })
        out.sort(key=lambda x: (x["due"] is None, x["due"] or "", x["name"]))
        return out

    # ---- Paying and skipping ----------------------------------------------------

    def post(self, bill_id: int, when: Optional[date] = None,
             amount_cents: Optional[int] = None) -> int:
        """Post the bill's oldest unposted occurrence, for amount_cents if it
        differs from the expected amount. Returns tx id."""
        when = when or date.today()
        if not isinstance(when, date):
            raise ValueError("when must be a date")
        b = self._get(bill_id)
        if not b["active"]:
            raise ValueError("bill is inactive")
        if b["account_id"] is None:
            raise ValueError("bill has no account to post to")
        due = self.oldest_unposted(b, today=when)
        if due is None:
            raise ValueError("bill has ended")
        if when != due:
            raise ValueError(
                f"bill is due {due.isoformat()}, not {when.isoformat()}")
        amount = self.expected_amount(b) if amount_cents is None else amount_cents
        check_cents(amount, "bill amount", positive=True)
        outgoing = b["kind"] == "bill"
        try:
            if b["transfer_account_id"] is not None:
                ends = (b["account_id"], b["transfer_account_id"])
                legs = Repository(self.conn).add_transfer(
                    *(ends if outgoing else ends[::-1]), when.isoformat(),
                    amount, memo=b["name"], commit=False)
                tx_id = legs[0] if outgoing else legs[1]
                self.conn.execute("UPDATE transactions SET bill_id = ? WHERE id = ?",
                                  (bill_id, tx_id))
            else:
                tx_id = self.conn.execute(
                    """INSERT INTO transactions
                       (account_id, date, payee_text, memo, status, amount_cents,
                        category_id, bill_id)
                       VALUES (?, ?, ?, ?, 'n', ?, ?, ?)""",
                    (b["account_id"], when.isoformat(), b["payee"] or b["name"],
                     b["name"], -amount if outgoing else amount,
                     b["category_id"], bill_id),
                ).lastrowid
            self.conn.execute(
                "UPDATE bills SET last_posted = ? WHERE id = ?",
                (when.isoformat(), bill_id),
            )
        except Exception:
            self.conn.rollback()
            raise
        self.conn.commit()
        return tx_id

    def enter_automatic(self, today: Optional[date] = None) -> list[str]:
        """Post every occurrence of the bills set to be entered by themselves
        that is close enough, missed ones included. Returns their names, one
        per posted occurrence."""
        today = today or date.today()
        entered = []
        for b in self.bills():
            if b["auto_days"] is None or b["account_id"] is None:
                continue
            horizon = today + timedelta(days=b["auto_days"])
            while (due := self.oldest_unposted(self._get(b["id"]), today)) \
                    and due <= horizon:
                self.post(b["id"], due)
                entered.append(b["name"])
        return entered

    def skip(self, bill_id: int, today: Optional[date] = None) -> str:
        """Skip the oldest unposted occurrence: pretend it was posted on its due date.
        Returns the skipped date. The bill stays active and recurs."""
        today = today or date.today()
        b = self._get(bill_id)
        if not b["active"]:
            raise ValueError("bill is inactive")
        due = self.oldest_unposted(b, today)
        if due is None:
            raise ValueError("bill has ended")
        self.conn.execute(
            "UPDATE bills SET last_posted = ? WHERE id = ?",
            (due.isoformat(), bill_id),
        )
        self.conn.commit()
        return due.isoformat()

    def set_active(self, bill_id: int, active: bool) -> None:
        self.conn.execute(
            "UPDATE bills SET active = ? WHERE id = ?", (1 if active else 0, bill_id)
        )
        self.conn.commit()

    def delete(self, bill_id: int) -> None:
        self.conn.execute("DELETE FROM bills WHERE id = ?", (bill_id,))
        self.conn.commit()


_FIELDS = ("name", "kind", "payee", "amount_cents", "day_of_month", "account_id",
           "category_id", "frequency", "start_date", "end_date", "auto_days",
           "varies", "estimate_from", "transfer_account_id")


def _occurrence(bill: sqlite3.Row, day: date) -> Optional[date]:
    """The bill's first due date on or after day, paid or not."""
    start = date.fromisoformat(bill["start_date"]) if bill["start_date"] else None
    if start:
        day = max(day, start)
    kind = FREQUENCIES[bill["frequency"]]
    anchor = bill["day_of_month"]
    if bill["frequency"] == "once":
        due = start if day <= start else None
    elif kind.days:
        due = start + timedelta(days=-(-(day - start).days // kind.days) * kind.days)
    elif bill["frequency"] == "semimonthly":
        other = anchor + 15 if anchor <= 15 else anchor - 15
        due = min(d for d in (_month_day(day, 0, anchor), _month_day(day, 0, other),
                              _month_day(day, 1, anchor), _month_day(day, 1, other))
                  if d >= day)
    else:
        passed = ((day.year - start.year) * 12 + day.month - start.month
                  if start else 0)
        ahead = -passed % kind.months
        due = _month_day(day, ahead, anchor)
        if due < day:
            due = _month_day(day, ahead + kind.months, anchor)
    if due and bill["end_date"] and due.isoformat() > bill["end_date"]:
        return None
    return due


def _month_day(d: date, months_ahead: int, day: int) -> date:
    """That day of a later month, or the last day of a shorter month."""
    y, m = divmod(d.year * 12 + d.month - 1 + months_ahead, 12)
    return date(y, m + 1, min(day, _days_in_month(y, m + 1)))


def _days_in_month(y: int, m: int) -> int:
    if m == 12:
        return 31
    return (date(y, m + 1, 1) - date(y, m, 1)).days
