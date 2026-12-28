"""Bills and deposits: recurring monthly items with due dates and posting."""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timezone
from typing import Optional

from .validate import check_iso_date, check_cents


class Bills:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add_bill(self, name: str, kind: str, payee: str, amount_cents: int,
                 day_of_month: int, account_id: Optional[int],
                 category_id: Optional[int]) -> int:
        if kind not in ("bill", "deposit"):
            raise ValueError("kind must be 'bill' or 'deposit'")
        if not name.strip():
            raise ValueError("bill name required")
        if not (1 <= day_of_month <= 31):
            raise ValueError("day_of_month must be 1-31")
        check_cents(amount_cents, "bill amount", positive=True)
        cur = self.conn.execute(
            """INSERT INTO bills
               (name, kind, payee, amount_cents, day_of_month,
                account_id, category_id)
               VALUES (?, ?, ?, ?, ?, ?, ?)""",
            (name.strip(), kind, payee.strip(), amount_cents,
             day_of_month, account_id, category_id),
        )
        self.conn.commit()
        return cur.lastrowid

    def bills(self, active_only: bool = True) -> list[sqlite3.Row]:
        sql = "SELECT * FROM bills"
        if active_only:
            sql += " WHERE active = 1"
        sql += " ORDER BY day_of_month, name"
        return self.conn.execute(sql).fetchall()

    def next_due(self, bill: sqlite3.Row, today: Optional[date] = None) -> date:
        """Next occurrence on or after today, respecting last_posted."""
        today = today or date.today()
        y, m = today.year, today.month
        day = min(bill["day_of_month"], _days_in_month(y, m))
        due = date(y, m, day)
        last = bill["last_posted"] or ""
        # advance while the occurrence was already posted OR is in the past
        while (last and str(due) <= last) or due < today:
            m += 1
            if m == 13:
                m, y = 1, y + 1
            day = min(bill["day_of_month"], _days_in_month(y, m))
            due = date(y, m, day)
        return due

    def oldest_unposted(self, bill: sqlite3.Row,
                        today: Optional[date] = None) -> date:
        """The occurrence to deal with next: the oldest one that was neither
        posted nor skipped. Unlike next_due it can be in the past (overdue).
        Months from before the bill was entered are never overdue."""
        today = today or date.today()
        last = bill["last_posted"] or ""
        if last:
            since = date.fromisoformat(last)
        else:
            # created_at is UTC; due dates are local calendar dates
            created = datetime.fromisoformat(bill["created_at"]).replace(
                tzinfo=timezone.utc).astimezone().date()
            since = created
        return self.next_due(bill, min(since, today))

    def upcoming(self, within_days: int = 31,
                 today: Optional[date] = None) -> list[dict]:
        """Active bills due within N days or overdue (negative days_away),
        each at its oldest unposted occurrence."""
        today = today or date.today()
        out = []
        for b in self.bills():
            due = self.oldest_unposted(b, today)
            if (due - today).days <= within_days:
                out.append({
                    "id": b["id"],
                    "name": b["name"],
                    "kind": b["kind"],
                    "payee": b["payee"],
                    "amount_cents": -b["amount_cents"] if b["kind"] == "bill"
                                    else b["amount_cents"],
                    "due": due.isoformat(),
                    "days_away": (due - today).days,
                    "account_id": b["account_id"],
                    "category_id": b["category_id"],
                })
        out.sort(key=lambda x: x["due"])
        return out

    def post(self, bill_id: int, when: Optional[date] = None) -> int:
        """Post the bill's oldest unposted occurrence. Returns tx id."""
        when = when or date.today()
        if not isinstance(when, date):
            raise ValueError("when must be a date")
        b = self.conn.execute(
            "SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
        if b is None:
            raise ValueError("bill not found")
        if not b["active"]:
            raise ValueError("bill is inactive")
        if b["account_id"] is None:
            raise ValueError("bill has no account to post to")
        due = self.oldest_unposted(b, today=when)
        if when != due:
            raise ValueError(
                f"bill is due {due.isoformat()}, not {when.isoformat()}")
        amount = -b["amount_cents"] if b["kind"] == "bill" else b["amount_cents"]
        try:
            cur = self.conn.execute(
                """INSERT INTO transactions
                   (account_id, date, payee_text, memo, status, amount_cents,
                    category_id)
                   VALUES (?, ?, ?, ?, 'n', ?, ?)""",
                (b["account_id"], when.isoformat(), b["payee"] or b["name"],
                 b["name"], amount, b["category_id"]),
            )
            self.conn.execute(
                "UPDATE bills SET last_posted = ? WHERE id = ?",
                (when.isoformat(), bill_id),
            )
        except Exception:
            self.conn.rollback()
            raise
        self.conn.commit()
        return cur.lastrowid

    def skip(self, bill_id: int, today: Optional[date] = None) -> str:
        """Skip the oldest unposted occurrence: pretend it was posted on its due date.
        Returns the skipped date. The bill stays active and recurs next month."""
        today = today or date.today()
        b = self.conn.execute(
            "SELECT * FROM bills WHERE id = ?", (bill_id,)).fetchone()
        if b is None:
            raise ValueError("bill not found")
        if not b["active"]:
            raise ValueError("bill is inactive")
        due = self.oldest_unposted(b, today)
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


def _days_in_month(y: int, m: int) -> int:
    if m == 12:
        return 31
    return (date(y, m + 1, 1) - date(y, m, 1)).days
