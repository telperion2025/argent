# Copyright (c) 2026 Andrew Christison. MIT licence, see LICENSE.
"""Bills tests: due-date math, clamping, posting, skipping."""

import datetime

from argent.core.bills import Bills, _days_in_month
from tests.harness import ArgentTestCase


class TestDueDates(ArgentTestCase):
    def setUp(self):
        super().setUp()
        self.bills = Bills(self.conn)
        import sqlite3
        self.conn.execute("INSERT INTO accounts (name, type) VALUES ('C', 'checking')")
        self.acct = self.conn.execute("SELECT id FROM accounts").fetchone()["id"]

    def _bill(self, day, last_posted="", kind="bill"):
        self.bills.add_bill("B", kind, "P", 1000, day, self.acct, None)
        b = self.conn.execute("SELECT * FROM bills ORDER BY id DESC").fetchone()
        if last_posted:
            self.conn.execute("UPDATE bills SET last_posted = ? WHERE id = ?",
                              (last_posted, b["id"]))
            b = self.conn.execute("SELECT * FROM bills WHERE id = ?",
                                  (b["id"],)).fetchone()
        return b

    def test_days_in_month(self):
        self.assertEqual(_days_in_month(2026, 2), 28)
        self.assertEqual(_days_in_month(2024, 2), 29)
        self.assertEqual(_days_in_month(2026, 4), 30)

    def test_clamping_short_months(self):
        b = self._bill(31)
        due = self.bills.next_due(b, datetime.date(2026, 2, 10))
        self.assertEqual(due, datetime.date(2026, 2, 28))

    def test_advance_past_last_posted_multiple_months(self):
        # last posted long ago: the while-loop must cross several months
        b = self._bill(5, last_posted="2026-01-05")
        due = self.bills.next_due(b, datetime.date(2026, 6, 20))
        self.assertEqual(due, datetime.date(2026, 7, 5))

    def test_never_posted_past_today_advances_once(self):
        b = self._bill(15)
        due = self.bills.next_due(b, datetime.date(2026, 6, 20))
        self.assertEqual(due, datetime.date(2026, 7, 15))

    def test_due_today_is_today(self):
        b = self._bill(20)
        due = self.bills.next_due(b, datetime.date(2026, 6, 20))
        self.assertEqual(due, datetime.date(2026, 6, 20))

    def test_upcoming_signs_and_window(self):
        self._bill(1, kind="deposit")
        rows = self.bills.upcoming(within_days=45, today=datetime.date(2026, 6, 20))
        dep = rows[0]
        self.assertEqual(dep["amount_cents"], 1000)  # deposit positive
        self.assertLessEqual(dep["days_away"], 45)

    def test_post_creates_transaction_and_updates_last(self):
        b = self._bill(5)
        tx = self.bills.post(b["id"], datetime.date(2026, 6, 5))
        row = self.conn.execute(
            "SELECT * FROM transactions WHERE id = ?", (tx,)).fetchone()
        self.assertEqual(row["amount_cents"], -1000)
        self.assertEqual(row["account_id"], self.acct)
        # next due is now next month
        b = self.conn.execute("SELECT * FROM bills WHERE id = ?",
                              (b["id"],)).fetchone()
        self.assertEqual(self.bills.next_due(b, datetime.date(2026, 6, 5)),
                         datetime.date(2026, 7, 5))

    def test_skip_advances_one_occurrence_and_stays_active(self):
        # regression: 'skip' used to deactivate the bill permanently
        b = self._bill(5)
        skipped = self.bills.skip(b["id"], datetime.date(2026, 6, 1))
        self.assertEqual(skipped, "2026-06-05")
        b = self.conn.execute("SELECT * FROM bills WHERE id = ?",
                              (b["id"],)).fetchone()
        self.assertEqual(b["active"], 1)
        # June's occurrence no longer upcoming; July's is
        due = self.bills.next_due(b, datetime.date(2026, 6, 6))
        self.assertEqual(due, datetime.date(2026, 7, 5))

    def test_add_bill_validation(self):
        with self.assertRaises(ValueError):
            self.bills.add_bill("X", "other", "P", 100, 5, self.acct, None)
        with self.assertRaises(ValueError):
            self.bills.add_bill("X", "bill", "P", 0, 5, self.acct, None)
        with self.assertRaises(ValueError):
            self.bills.add_bill("X", "bill", "P", 100, 32, self.acct, None)

    def test_set_active_and_delete(self):
        b = self._bill(5)
        self.bills.set_active(b["id"], False)
        self.assertEqual(len(self.bills.bills()), 0)
        self.assertEqual(len(self.bills.bills(active_only=False)), 1)
        self.bills.delete(b["id"])
        self.assertEqual(len(self.bills.bills(active_only=False)), 0)
